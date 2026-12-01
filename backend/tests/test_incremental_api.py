import os
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from backend.core.database import get_db
from backend.api.model_dependencies import get_manager
from backend.inference.manager import ModelManager
from backend.main import create_app
from db.import_common import ROOT
from export_curves import build_pareto_json


@unittest.skipUnless(os.getenv("LIGHTGNN_INTEGRATION_TESTS") == "1", "Requires the initialized local MovieLens database")
class IncrementalApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient

        cls.stack = ExitStack()
        cls.addClassCleanup(cls.stack.close)
        cls.curve_dir = Path(cls.stack.enter_context(tempfile.TemporaryDirectory()))
        cls.stack.enter_context(patch.dict(os.environ, {"LIGHTGNN_CURVES_PATH": str(cls.curve_dir / "pareto_curve_data.json")}))
        cls.app = create_app()
        cls.client = cls.stack.enter_context(TestClient(cls.app, base_url="http://testserver/api/v1/"))
        cls.conn = cls.stack.enter_context(cls.app.state.db_pool.connection())
        cls.stack.enter_context(cls.conn.transaction(force_rollback=True))
        cls.app.dependency_overrides[get_db] = lambda: cls.conn

    def get_json(self, path, **kwargs):
        response = self.client.get(path, **kwargs)
        self.assertEqual(response.status_code, 200, response.text[:500])
        return response.json()

    def actor(self):
        response = self.client.post("auth/guest")
        self.assertEqual(response.status_code, 201)
        return {"Authorization": "Bearer " + response.json()["access_token"]}

    def view(self, actor, movie, seconds):
        response = self.client.post(f"movies/{movie}/views", headers=actor, json={"dwell_seconds": seconds})
        self.assertEqual(response.status_code, 201)

    def preference(self, actor, movie, **fields):
        response = self.client.put(f"me/movies/{movie}/preference", headers=actor, json=fields)
        self.assertEqual(response.status_code, 200)

    def switch(self, actor, persona):
        response = self.client.put("me/context", headers=actor, json={"persona_app_user_id": persona})
        self.assertEqual(response.status_code, 200)

    def test_taste_visibility_statistics_and_isolation(self):
        self.assertEqual(self.conn.execute("SELECT current_user AS role").fetchone()["role"], "lightgnn_app")
        path = "me/profile/taste"
        self.assertEqual(self.client.get(path).status_code, 401)
        actor, other = self.actor(), self.actor()
        cold = self.get_json(path, headers=actor)
        self.assertTrue(cold["is_cold_start"])
        self.assertEqual(cold["activity_timeline"], [])
        self.assertIsNone(cold["overview"]["avg_rating"])
        for query in ("top_people=0", "top_people=21", "top_unrated=21"):
            self.assertEqual(self.client.get(f"{path}?{query}", headers=actor).status_code, 422)
        self.view(actor, 1, 25)
        self.view(actor, 1, 45)
        self.view(other, 1, 1000)
        for movie, fields in [(2, {"rating": 4.5}), (3, {"is_disliked": True}), (4, {"is_hidden": True})]:
            self.view(actor, movie, 200)
            self.preference(actor, movie, **fields)
        own = self.get_json(path + "?top_people=1&top_unrated=1", headers=actor)
        summary = own["overview"]
        self.assertEqual((summary["view_count"], summary["movie_count"], summary["interaction_count"]), (4, 3, 6))
        self.assertEqual(summary["avg_rating"], 4.5)
        self.assertAlmostEqual(summary["rating_delta"], 4.5 - summary["catalog_avg_rating"])
        self.assertEqual(summary["star_distribution"]["4.5"], 1)
        self.assertEqual(sum(m["view_count"] for m in own["activity_timeline"]), 4)
        self.assertEqual(len(own["top_directors"]), 1)
        self.assertTrue(1 <= len(own["top_actors"][0]["representative_movies"]) <= 3)
        self.assertEqual(sum(own["decade_distribution"].values()), 3)
        self.assertEqual(sum(own["runtime_buckets"].values()), 3)
        self.assertEqual(own["unrated_high_dwell"][0]["dwell_seconds"], 70)
        self.assertEqual(own["unrated_high_dwell"][0]["movie"]["movie_id"], 1)

        persona = self.get_json("personas")[0]["app_user_id"]
        self.switch(actor, persona)
        self.switch(other, persona)
        base = self.get_json(path, headers=actor)
        self.assertGreater(base["overview"]["rating_count"], 0)
        self.assertEqual(base["context"]["persona"]["app_user_id"], persona)
        rated = self.get_json("me/history/interactions", headers=actor)["items"][0]["movie"]["movie_id"]
        self.preference(actor, rated, is_hidden=True)
        self.view(actor, rated, 900)
        self.assertEqual(self.get_json(path, headers=actor)["overview"]["rating_count"], base["overview"]["rating_count"] - 1)
        self.assertEqual(self.get_json(path, headers=actor)["overview"]["view_count"], 0)
        self.view(other, 1, 13)
        self.assertEqual(self.get_json(path, headers=other)["overview"]["view_count"], 1)
        self.assertEqual(self.get_json(path, headers=other)["overview"]["rating_count"], base["overview"]["rating_count"])
        self.switch(actor, None)
        self.assertEqual(self.get_json(path + "?top_people=1&top_unrated=1", headers=actor), own)

    def test_catalog_filters_and_sorts(self):
        legacy = self.get_json("movies?q=Toy+Story&genre=Animation&year=1995&model_only=true&sort=title&page_size=1")
        self.assertEqual(set(legacy), {"items", "page", "page_size", "total"})
        self.assertEqual(legacy["items"][0]["movie_id"], 1)
        for field in ("backdrop_path", "runtime_minutes", "ml_avg_rating", "ml_rating_count", "tmdb_rating", "directors", "alternate_poster_url"):
            self.assertIn(field, legacy["items"][0])
        director = legacy["items"][0]["directors"][0]
        matching = self.get_json("movies", params={"director": director, "year_min": 1995, "year_max": 1995,
                                 "min_runtime": 60, "max_runtime": 110, "min_rating": 3, "has_poster": True, "has_backdrop": True})
        self.assertIn(1, [m["movie_id"] for m in matching["items"]])
        missing = self.get_json("movies?has_poster=false&has_backdrop=false&page_size=2")
        self.assertTrue(all(not (m["poster_url"] or m["alternate_poster_url"] or m["backdrop_path"]) for m in missing["items"]))
        for sort in ("rating", "hidden_gems", "runtime_asc"):
            result = self.get_json("movies", params={"sort": sort, "page_size": 4})
            items = result["items"]
            self.assertEqual(len(items), 4)
            if sort == "rating":
                self.assertTrue(all(m["ml_rating_count"] >= 50 for m in items))
                keys = [(-m["ml_avg_rating"], -m["ml_rating_count"], m["movie_id"]) for m in items]
            elif sort == "hidden_gems":
                self.assertTrue(all(100 <= m["ml_rating_count"] <= 3000 and m["ml_avg_rating"] >= 3.85 for m in items))
                keys = [(-m["ml_avg_rating"], -(m["tmdb_rating"] or -1), -m["ml_rating_count"], m["movie_id"]) for m in items]
            else:
                keys = [(m["runtime_minutes"], -m["popularity_score"], m["movie_id"]) for m in items]
            self.assertEqual(keys, sorted(keys))
        for query in ("year_min=2000&year_max=1999", "min_runtime=100&max_runtime=99", "min_rating=6"):
            self.assertEqual(self.client.get("movies?" + query).status_code, 422)

    def test_curve_sources(self):
        data = self.get_json("evaluation/curves")
        self.assertEqual(data["source"], "registry_fallback")
        self.assertEqual(data["metric_split"]["source_file"], "tstMat.pkl")
        self.assertTrue(data["series"]["v2_full_lightgnn"])
        build_pareto_json(self.curve_dir, ROOT / "stage3_agg_summary.csv", ROOT / "stage3_agg_v2_summary.csv", .1396, .1473)
        path = self.app.state.curves_path
        self.addCleanup(path.unlink, missing_ok=True)
        exported = self.get_json("evaluation/curves?version_line=v1_no_ureg")
        self.assertEqual(exported["source"], "pareto_json")
        self.assertEqual(set(exported["series"]), {"v1_no_ureg"})
        self.assertEqual(len(exported["series"]["v1_no_ureg"]), 12)
        self.assertEqual(self.client.get("evaluation/curves?version_line=invalid").status_code, 422)
        path.write_text("{", encoding="utf-8")
        self.assertEqual(self.client.get("evaluation/curves").status_code, 503)

    def test_similar_strategies_and_errors(self):
        for movie, strategy in [(1, "model"), (226, "genre_fallback")]:
            data = self.get_json(f"movies/{movie}/similar?top_k=4")
            self.assertEqual(data["source"], strategy)
            self.assertEqual(len(data["items"]), 4)
            self.assertNotIn(movie, [m["movie"]["movie_id"] for m in data["items"]])
            scores = [m["similarity_score"] for m in data["items"]]
            self.assertEqual(scores, sorted(scores, reverse=True))
            self.assertTrue(all(-1 <= s <= 1 for s in scores))
            self.assertEqual(data["inference_ms"] is None, strategy == "genre_fallback")
        for suffix, status in [("2147483647/similar", 404), ("1/similar?top_k=31", 422),
                               ("1/similar?model_key=missing", 404), ("1/similar?model_key=01_mid_teacher_l4", 409)]:
            self.assertEqual(self.client.get("movies/" + suffix).status_code, status)
        missing = ModelManager(self.curve_dir, self.app.state.model_manager.catalog_shape, 1)
        with patch.dict(self.app.dependency_overrides, {get_manager: lambda: missing}):
            self.assertEqual(self.client.get("movies/1/similar").status_code, 503)
            self.assertEqual(self.client.get("movies/226/similar").status_code, 200)
