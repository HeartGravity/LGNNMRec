set -e

TRN_MAT="./Datasets/ml20m/trnMat.pkl"
OUT_ROOT="./exported_models"
BASE="outModels/ml20m"

# 1. Stage 1 Teacher (6层)
python export_sparse.py \
  --ckpt "${BASE}/stage1_teacher/teacher_l6_d128.mod" \
  --trn-mat "${TRN_MAT}" --out-dir "${OUT_ROOT}" \
  --name 01_teacher_l6 --stage teacher --gnn-layer 6 \
  --dtype both --export-mobile --verify

# 2. Stage 2 Mid-Teacher (4层，注意核对 --inspect 是否自带增强图)
python export_sparse.py \
  --ckpt "${BASE}/stage2_mid_teacher/mid_teacher_l4_d128_aug.mod" \
  --trn-mat "${TRN_MAT}" --out-dir "${OUT_ROOT}" \
  --name 02_mid_teacher_l4 --stage mid_teacher --gnn-layer 4 \
  --dtype both --verify

# 3. Stage 3 LightGNN v2 代表性剪枝档位 (2层)
for PRN in 06 10 11 12; do
  python export_sparse.py \
    --ckpt "${BASE}/stage3_student/v2_full_lightgnn/student_l2_d128_prn${PRN}.mod" \
    --trn-mat "${TRN_MAT}" --out-dir "${OUT_ROOT}" \
    --name "03_lightgnn_v2_prn${PRN}" --stage student --gnn-layer 2 \
    --dtype both --export-mobile --verify
done