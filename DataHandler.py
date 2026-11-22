import pickle
import numpy as np
from scipy.sparse import csr_matrix, coo_matrix, dok_matrix
from Params import args
import scipy.sparse as sp
from Utils.TimeLogger import log
import torch as t
import torch.utils.data as data
import torch.utils.data as dataloader
import torch_sparse
import scipy

import random as rd


t.manual_seed(args.seed)
t.cuda.manual_seed_all(args.seed)
t.backends.cudnn.deterministic = True
np.random.seed(args.seed)
rd.seed(args.seed)

class DataHandler:
	def __init__(self):
		if args.dataset == 'yelp':
			predir = './Datasets/sparse_yelp/'
		elif args.dataset == 'gowalla':
			predir = './Datasets/sparse_gowalla/'
		elif args.dataset == 'amazon':
			predir = './Datasets/sparse_amazon/'
		elif args.dataset == 'ml-100k':
			predir = './Datasets/sparse_ml100k/'
		elif args.dataset == 'ml-20m':
			predir = './Datasets/sparse_ml20m/'
	
		self.predir = predir
		self.trnfile = predir + 'trnMat.pkl'
		self.tstfile = predir + 'tstMat.pkl'
		self.adj_aug_layer = args.adj_aug_layer
		self.adj_aug = args.adj_aug
		self.adj_aug_sample = args.adj_aug_sample
		self.adj_aug_sample_ratio = args.adj_aug_sample_ratio
		self.train_middle_model = args.train_middle_model
		self.adj_aug_sample_random = args.adj_aug_sample_random

	def loadOneFile(self, filename):
		with open(filename, 'rb') as fs:
			ret = (pickle.load(fs) != 0).astype(np.float32)
		if type(ret) != coo_matrix:
			ret = sp.coo_matrix(ret)
		return ret

	def normalizeAdj(self, mat):
		flag = False
		if isinstance(mat, scipy.sparse._csr.csr_matrix):
			pass
		
		elif isinstance(mat, torch_sparse.tensor.SparseTensor):
			mat = mat.to_scipy(layout='csr')
			flag = 	True
		else:
			pass

		degree = np.array(mat.sum(axis=-1))
		dInvSqrt = np.reshape(np.power(degree, -0.5), [-1])
		dInvSqrt[np.isinf(dInvSqrt)] = 0.0
		dInvSqrtMat = sp.diags(dInvSqrt)
		res =  (dInvSqrtMat.dot(mat.dot(dInvSqrtMat))).tocoo()

		if flag:
			res = torch_sparse.SparseTensor.from_scipy(res).cuda()

		return res


	def makeTorchAdj(self, mat):
		a = sp.csr_matrix((args.user, args.user))
		b = sp.csr_matrix((args.item, args.item))
		mat = sp.vstack([sp.hstack([a, mat]), sp.hstack([mat.transpose(), b])])
		mat = (mat != 0) * 1.0  # type: scipy.sparse._csr.csr_matrix
		
		ori_Adj = torch_sparse.SparseTensor.from_scipy(mat).cuda()		
		I = torch_sparse.SparseTensor.eye(mat.shape[0]).cuda()		
		
		mat = (mat + sp.eye(mat.shape[0])) * 1.0
		mat = self.normalizeAdj(mat)
		
		idxs = t.from_numpy(np.vstack([mat.row, mat.col]).astype(np.int64))
		vals = t.from_numpy(mat.data.astype(np.float32))
		rows = t.from_numpy(mat.row.astype(np.int64))
		cols = t.from_numpy(mat.col.astype(np.int64))		
		shape = t.Size(mat.shape)

		# adj_tea =  t.sparse.FloatTensor(idxs, vals, shape).cuda()
		# adj_stu =  torch_sparse.SparseTensor.from_torch_sparse_coo_tensor(adj_tea).cuda()
		adj_coo = t.sparse_coo_tensor(idxs, vals, shape).coalesce().cuda()
		adj_stu = torch_sparse.SparseTensor.from_torch_sparse_coo_tensor(adj_coo).cuda()
		adj_tea = adj_coo.to_sparse_csr()
	
		# print("#####################adj_stu requires_grad##########################")
		# print(adj_stu.requires_grad())
		
		if self.adj_aug:
			import os
			# 每个节点最多保留的高阶增强边数量（ml-20m 推荐 100~200，总边数约 1600万~3300万，与原图同量级）
			top_k_per_node = 100
			cache_path = os.path.join(
				self.predir,
				f'closure_adj_l{self.adj_aug_layer}_topk{top_k_per_node}.npz'
			)
			if os.path.exists(cache_path):
				log(f'Loading cached closure_Adj_norm from {cache_path}')
				closure_Adj_norm_sp = sp.load_npz(cache_path).tocoo()
			else:
				log(f'Computing high-order closure adjacency in chunks (top_k={top_k_per_node}/node)...')
				ori_Adj_sp = ori_Adj.to_scipy(layout='csr').astype(np.float32)
				num_nodes = ori_Adj_sp.shape[0]
				I_sp = sp.eye(num_nodes, format='csr', dtype=np.float32)
				last_An_sp = ori_Adj_sp
				closure_Adj_sp = (I_sp + ori_Adj_sp).tocsr()

				chunk_size = 2000  # 每次只算 2000 行，峰值内存 < 1.5GB
				for i in range(self.adj_aug_layer):
					rows_list, cols_list, vals_list = [], [], []
					for start in range(0, num_nodes, chunk_size):
						end = min(start + chunk_size, num_nodes)
						# 仅计算 [start:end] 行的 2 跳连接
						block = (last_An_sp[start:end] @ ori_Adj_sp).tocsr()
						for r_offset in range(end - start):
							row_start = block.indptr[r_offset]
							row_end = block.indptr[r_offset + 1]
							if row_start == row_end:
								continue
							c_idx = block.indices[row_start:row_end]
							v_val = block.data[row_start:row_end]
							# 剔除自环（2跳回到自身）
							mask = c_idx != (start + r_offset)
							c_idx, v_val = c_idx[mask], v_val[mask]
							if len(v_val) > top_k_per_node:
								top_idx = np.argpartition(v_val, -top_k_per_node)[-top_k_per_node:]
								c_idx = c_idx[top_idx]
								v_val = v_val[top_idx]
							rows_list.append(np.full(len(c_idx), start + r_offset, dtype=np.int32))
							cols_list.append(c_idx.astype(np.int32))
							vals_list.append(v_val.astype(np.float32))

					all_r = np.concatenate(rows_list)
					all_c = np.concatenate(cols_list)
					all_v = np.concatenate(vals_list)
					next_An_csr = sp.csr_matrix((all_v, (all_r, all_c)), shape=(num_nodes, num_nodes), dtype=np.float32)
					# 保证增强图对称性（取上三角与转置的均值/最大值，防止单向 Top-K 破坏对称归一化）
					next_An_csr = 0.5 * (next_An_csr + next_An_csr.T)
					log(f'Augment layer {i+1}: pruned symmetric 2-hop nnz = {next_An_csr.nnz}')

					closure_Adj_sp = closure_Adj_sp + next_An_csr
					last_An_sp = next_An_csr

				closure_Adj_norm_sp = self.normalizeAdj(closure_Adj_sp)
				sp.save_npz(cache_path, closure_Adj_norm_sp)
				log(f'Saved cached closure_Adj_norm to {cache_path}')

			closure_Adj_norm = torch_sparse.SparseTensor.from_scipy(closure_Adj_norm_sp).cuda()
		else:
			closure_Adj = None
			closure_Adj_norm = None
			
		#return adj_tea,adj_stu, closure_Adj_norm, (clo_rows, clo_cols) #(rows, cols)

		if self.train_middle_model:
			clo_rows, clo_cols,  _ = closure_Adj_norm.coo()
			return adj_tea, adj_stu, closure_Adj_norm, (clo_rows, clo_cols)
		else:
			return adj_tea, adj_stu, closure_Adj_norm, (rows, cols)

		
	def LoadData(self):
		trnMat = self.loadOneFile(self.trnfile)
		tstMat = self.loadOneFile(self.tstfile)
		args.user, args.item = trnMat.shape		

		self.adj_tea, self.adj_stu, self.adj_closure, self.indices = self.makeTorchAdj(trnMat)
		
		trnData = TrnData(trnMat)
		self.trnLoader = dataloader.DataLoader(trnData, batch_size=args.batch, shuffle=True, num_workers=0)
		tstData = TstData(tstMat, trnMat)
		self.tstLoader = dataloader.DataLoader(tstData, batch_size=args.tstBat, shuffle=False, num_workers=0)

class TrnData(data.Dataset):
	def __init__(self, coomat):
		self.rows = coomat.row 
		self.cols = coomat.col 
		self.dokmat = coomat.todok() 
		self.negs = np.zeros(len(self.rows)).astype(np.int32)
		self.csrmat = coomat.tocsr()

	# def negSampling(self):
	# 	for i in range(len(self.rows)):
	# 		u = self.rows[i]
	# 		while True:
	# 			iNeg = np.random.randint(args.item)
	# 			if (u, iNeg) not in self.dokmat:
	# 				break
	# 		self.negs[i] = iNeg

	def negSampling(self):
		n = len(self.rows)
		negs = np.random.randint(0, args.item, size=n, dtype=np.int32)
		invalid = np.asarray(self.csrmat[self.rows, negs]).ravel() != 0
		while invalid.any():
			negs[invalid] = np.random.randint(0, args.item, size=int(invalid.sum()), dtype=np.int32)
			invalid[invalid] = np.asarray(self.csrmat[self.rows[invalid], negs[invalid]]).ravel() != 0
		self.negs = negs
	
	def __len__(self):
		return len(self.rows)

	def __getitem__(self, idx):
		return self.rows[idx], self.cols[idx], self.negs[idx]

class TstData(data.Dataset):
	def __init__(self, coomat, trnMat):
		self.csrmat = (trnMat.tocsr() != 0) * 1.0

		tstLocs = [None] * coomat.shape[0]
		tstUsrs = set()
		for i in range(len(coomat.data)):
			row = coomat.row[i]
			col = coomat.col[i]
			if tstLocs[row] is None:
				tstLocs[row] = list()
			tstLocs[row].append(col)
			tstUsrs.add(row)
		tstUsrs = np.array(list(tstUsrs))
		self.tstUsrs = tstUsrs
		self.tstLocs = tstLocs

	def __len__(self):
		return len(self.tstUsrs)

	def __getitem__(self, idx):
		return self.tstUsrs[idx], np.reshape(self.csrmat[self.tstUsrs[idx]].toarray(), [-1])
