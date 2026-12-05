import json
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
from pydantic import ValidationError

from backend.api.profile import taste_summary
from backend.evaluation.curves import read_curves
from backend.inference.engine import ModelSpec, ModelUnavailable, PreparedModel
from backend.schemas.accounts import Me, Profile
from backend.schemas.movies import CatalogQuery
from db.import_common import ROOT
from export_curves import build_pareto_json


class IncrementalTests(unittest.TestCase):
    def test_taste_dimensions_representatives_and_bucket_boundaries(self):
        context = Me(user=Profile(app_user_id=1, account_type="registered", email=None,
                                  display_name="Test", preferred_genres=[], onboarding_completed=False))
        when = datetime(2025, 1, 1, tzinfo=UTC)
        movies = [
            dict(movie_id=i, title=str(i), poster_url=None, alternate_poster_url=None, release_year=year,
                 runtime_minutes=minutes, ml_rating_count=counts, rating=2, genres=[genre],
                 directors=["Director"], cast_names=["Actor"], first_at=when, last_at=when, activity_at=when,
                 watched_at=None, is_favorite=i == 4, is_disliked=False, view_months={}, visits=0, dwell=0)
            for i, (year, minutes, counts, genre) in enumerate([
                (1950, 90, 99, "Action"), (1990, 120, 100, "Drama"),
                (1999, 150, 999, "Action"), (2000, 151, 1000, "Drama"),
            ], 1)
        ]
        result = taste_summary(context, movies, 3.5, 1, 1)
        card = result.persona_card
        self.assertEqual(card.archetype_title, "经典回望者")
        self.assertEqual(card.badges, ["经典回望者", "严选影评人"])
        self.assertEqual((card.vintage_index, card.genre_diversity, card.mainstream_index, card.niche_index), (.75, .5, .25, .25))
        self.assertAlmostEqual(card.strictness_index, 2 / 3)
        self.assertEqual(result.runtime_buckets, {"<=90": 1, "91-120": 1, "121-150": 1, ">150": 1})
        self.assertEqual(result.overview.rating_delta, -1.5)
        self.assertEqual([m.movie_id for m in result.top_directors[0].representative_movies], [4, 1, 2])

    def test_cosine_uses_final_items_excludes_self_and_zero_norms(self):
        spec = ModelSpec("test", "", "", 1, 1, 6, 2, 1, False, "sum")
        matrix = np.array([[100, 100], [1, 0], [3, 0], [1, 0], [2, 2], [0, 0], [-1, 0]], dtype=np.float32)
        matrix.flags.writeable = False
        model = PreparedModel(spec, matrix, (), 0, 0)
        ranked = model.similar_items(0, 12)
        self.assertEqual([idx for idx, _ in ranked], [1, 2, 3, 5])
        np.testing.assert_allclose([score for _, score in ranked], [1, 1, 1 / np.sqrt(2), -1])
        self.assertEqual(model.similar_items(4, 2), [])
        with self.assertRaises(ModelUnavailable):
            model.similar_items(6, 1)

    def test_catalog_validation(self):
        for bad in ({"year_min": 2001, "year_max": 2000}, {"year": 1980, "year_min": 1990},
                    {"min_runtime": -1}, {"min_runtime": 101, "max_runtime": 100},
                    {"min_rating": 5.1}, {"director": " "}, {"page_size": 101}):
            with self.subTest(bad=bad), self.assertRaises(ValidationError):
                CatalogQuery(**bad)
        self.assertEqual(CatalogQuery(year=2000, year_min=2000, year_max=2000).year, 2000)

    def test_both_training_csv_curves_work_without_exported_assets(self):
        with tempfile.TemporaryDirectory() as temp:
            curves = read_curves(Path(temp) / "missing.json", [], "all", ROOT)
        self.assertEqual(curves.source, "training_csv")
        self.assertEqual([len(points) for points in curves.series.values()], [12, 12])
        for points in curves.series.values():
            self.assertEqual(points[0].target_edge_ratio, 1.0)
            self.assertIsNotNone(points[0].recall20)
            self.assertIsNone(points[0].disk_fp16_mib)
            self.assertFalse(points[0].is_online_enabled)

    def test_real_export_format_and_registry_flag(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            meta = {"edge_preserve_ratio": .25, "emb_preserve_ratio": .5, "raw_ckpt_mb": 20,
                    "exports": {"fp16": {"size_mb": 2}}, "mobile": {"item_final_dense_int8_mb": .75}}
            for name in ("00_teacher_l6", "v2_prn11"):
                (root / name).mkdir()
                (root / name / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
            build_pareto_json(root, ROOT / "stage3_agg_summary.csv", ROOT / "stage3_agg_v2_summary.csv", .1396, .1473)
            path = root / "pareto_curve_data.json"
            rows = [{"model_key": "v2_prn11", "is_online_enabled": True}]
            curves = read_curves(path, rows, "all")
            self.assertEqual(curves.source, "pareto_json")
            self.assertEqual(curves.baselines.teacher.recall20, .1396)
            for points in curves.series.values():
                self.assertEqual([p.prn_step for p in points], list(range(1, 13)))
                self.assertEqual(points[0].target_emb_ratio, 1.0)
                self.assertIsNone(points[0].disk_fp16_mib)
            self.assertTrue(curves.series["v2_full_lightgnn"][10].is_online_enabled)
            for point in (curves.baselines.teacher, curves.series["v2_full_lightgnn"][10]):
                self.assertEqual((point.edge_preserve_ratio, point.emb_preserve_ratio), (.25, .5))
                self.assertEqual((point.disk_fp16_mib, point.mobile_int8_mib), (2, .75))
            self.assertFalse(curves.series["v1_no_ureg"][10].is_online_enabled)
            self.assertEqual(set(read_curves(path, rows, "v1_no_ureg").series), {"v1_no_ureg"})


if __name__ == "__main__":
    unittest.main()
