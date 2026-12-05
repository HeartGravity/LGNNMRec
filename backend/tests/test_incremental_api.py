import os
import tempfile
import unittest
from contextlib import ExitStack, nullcontext
from pathlib import Path
from unittest.mock import Mock, patch

from backend.core.database import get_db, get_pool
from psycopg.types.json import Jsonb
from redis.exceptions import ConnectionError as RedisConnectionError
from backend.api.model_dependencies import get_manager
from backend.core.catalog_cache import CatalogCache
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
        cls.stack.enter_context(patch.dict(os.environ, {
            "LIGHTGNN_CURVES_PATH": str(cls.curve_dir / "pareto_curve_data.json"), "LIGHTGNN_REDIS_URL": "",
        }))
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
        self.assertEqual([(film["movie_id"], film["rating"]) for film in own["highlights"]], [(2, 4.5)])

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

    def test_timeline_filters_restore_and_dwell_are_isolated(self):
        actor, other = self.actor(), self.actor()
        path = "me/history/timeline"
        self.preference(actor, 1, rating=4.5, is_favorite=True, watched=True)
        self.preference(actor, 2, rating=2)
        self.preference(actor, 3, is_disliked=True)
        created = self.client.post("movies/4/views", headers=actor, json={"persona_app_user_id": None})
        self.assertEqual(created.status_code, 201)
        view_id = created.json()["view_id"]
        dwell = f"movies/4/views/{view_id}"
        self.assertEqual(self.client.put(dwell, headers=other, json={"dwell_seconds": 99}).status_code, 404)
        for seconds in (35, 12):
            self.assertEqual(self.client.put(dwell, headers=actor, json={"dwell_seconds": seconds}).status_code, 204)
        visits = self.get_json(path, headers=actor, params={"filter": "views"})
        self.assertEqual(visits["items"][0]["dwell_seconds"], 35)
        self.assertEqual(self.get_json(path, headers=actor)["total"], 4)
        self.assertEqual(self.get_json(path, headers=actor, params={"page": 2, "page_size": 2})["total"], 4)
        for name, ids in [("favorites", {1}), ("negative", {2, 3}), ("hidden", set())]:
            data = self.get_json(path, headers=actor, params={"filter": name})
            self.assertEqual({entry["movie"]["movie_id"] for entry in data["items"]}, ids)

        persona = self.get_json("personas")[0]["app_user_id"]
        self.switch(actor, persona)
        self.switch(other, persona)
        self.assertEqual(self.client.post("movies/4/views", headers=actor, json={"persona_app_user_id": None}).status_code, 409)
        self.assertEqual(self.client.put(dwell, headers=actor, json={"dwell_seconds": 44}).status_code, 204)
        self.assertEqual(self.get_json(path, headers=actor, params={"filter": "views"})["total"], 0)
        original = self.get_json(path, headers=actor, params={"page_size": 1})["items"][0]
        movie_id = original["movie"]["movie_id"]
        self.preference(actor, movie_id, rating=4.5, is_hidden=True, watched=True)
        self.view(actor, movie_id, 60)
        hidden = self.get_json(path, headers=actor, params={"filter": "hidden"})
        self.assertEqual(hidden["total"], 1)
        self.assertTrue(hidden["items"][0]["has_override"])
        self.assertTrue(hidden["items"][0]["is_hidden"])
        self.assertEqual(hidden["items"][0]["override_rating"], 4.5)
        self.assertEqual(self.get_json(path, headers=actor, params={"filter": "views"})["total"], 0)
        self.assertEqual(self.get_json(path, headers=other, params={"filter": "hidden"})["total"], 0)

        self.preference(actor, movie_id, rating=4.5, watched=True, is_hidden=False)
        restored = self.get_json(f"me/movies/{movie_id}/preference", headers=actor)
        self.assertEqual(restored["rating"], 4.5)
        self.assertIsNotNone(restored["watched_at"])
        self.assertEqual(self.get_json(path, headers=actor, params={"filter": "views"})["total"], 1)
        self.preference(actor, movie_id)
        cleared = self.get_json(f"me/movies/{movie_id}/preference", headers=actor)
        self.assertIsNone(cleared["updated_at"])
        self.assertEqual(cleared["baseline_rating"], original["rating"])
        self.switch(actor, None)
        self.assertEqual(self.get_json(path, headers=actor, params={"filter": "views"})["items"][0]["dwell_seconds"], 44)

    def test_timeline_groups_days_and_applies_chart_filters_before_pagination(self):
        actor = self.actor()
        account_id = self.get_json("me", headers=actor)["user"]["app_user_id"]
        self.preference(actor, 1, rating=4.5, is_favorite=True)
        self.conn.execute("UPDATE lightgnn.app_movie_preferences SET updated_at = %s WHERE app_user_id = %s",
                          ("2025-05-01T10:00:00+08:00", account_id))
        for timestamp, seconds in (("2025-04-30T20:00:00+08:00", 20), ("2025-05-01T00:30:00+08:00", 30),
                                   ("2025-05-01T11:00:00+08:00", 45)):
            made = self.client.post("movies/1/views", headers=actor, json={"dwell_seconds": seconds})
            self.assertEqual(made.status_code, 201)
            self.conn.execute("UPDATE lightgnn.app_movie_views SET viewed_at = %s WHERE view_id = %s",
                              (timestamp, made.json()["view_id"]))

        path = "me/history/timeline"
        first = self.get_json(path, headers=actor, params={"page_size": 1})
        self.assertEqual(first["total"], 2)
        self.assertEqual(len(first["items"]), 1)
        merged = first["items"][0]
        self.assertEqual((merged["kind"], merged["rating"], merged["view_count"], merged["dwell_seconds"]), ("interaction", 4.5, 2, 75))
        self.assertEqual(merged["event_at"], "2025-05-01T03:00:00Z")
        may = self.get_json(path, headers=actor, params={"month": "2025-05", "genre": "Animation", "decade": 1990})
        self.assertEqual(may["total"], 1)
        self.assertEqual((may["items"][0]["view_count"], may["items"][0]["dwell_seconds"]), (1, 45))
        no_match = self.get_json(path, headers=actor, params={"genre": "Western"})
        self.assertEqual(no_match["total"], 0)
        self.assertEqual(self.get_json(path, headers=actor, params={"runtime": "<=90"})["total"], 2)
        self.assertEqual(self.get_json(path, headers=actor, params={"runtime": ">150"})["total"], 0)
        movie = self.get_json("movies/1")
        for param, field in (("director", "directors"), ("actor", "cast_names")):
            self.assertTrue(movie[field])
            self.assertEqual(self.get_json(path, headers=actor, params={param: movie[field][0]})["total"], 2)
        self.assertEqual(self.get_json("me/history/views", headers=actor)["total"], 3)

    def test_onboarding_and_persona_hits_use_current_recommendation_list(self):
        class TransactionPool:
            def connection(inner_self):
                return nullcontext(self.conn)

        with patch.dict(self.app.dependency_overrides, {get_pool: TransactionPool}):
            actor = self.actor()
            preferences = {"preferred_genres": ["Animation"], "favorite_movie_ids": [1]}
            bad = self.client.put("me/onboarding", headers=actor, json={**preferences, "favorite_movie_ids": [1, 2147483647]})
            self.assertEqual(bad.status_code, 422)
            self.assertFalse(self.get_json("me", headers=actor)["user"]["onboarding_completed"])
            self.preference(actor, 1, rating=3.5, watched=True, is_disliked=True)
            for _ in range(2):
                saved = self.client.put("me/onboarding", headers=actor, json=preferences)
                self.assertEqual(saved.status_code, 200, saved.text)
                self.assertTrue(saved.json()["user"]["onboarding_completed"])
            preferred = self.get_json("me/movies/1/preference", headers=actor)
            self.assertTrue(preferred["is_favorite"] and preferred["watched_at"])
            self.assertFalse(preferred["is_disliked"])
            self.assertEqual(preferred["rating"], 3.5)
            personal = self.get_json("me/recommendations", headers=actor, params={"include_test_hits": True})
            self.assertEqual(personal["strategy"], "cold_start_graph")
            self.assertEqual(personal["seed_count"], 1)
            self.assertIsNone(personal["test_evaluation"])

            persona = self.get_json("personas")[0]
            self.switch(actor, persona["app_user_id"])
            default = self.get_json("me/recommendations", headers=actor)
            removed = default["items"][0]["movie"]["movie_id"]
            self.preference(actor, removed, is_hidden=True)
            tested = self.get_json("me/recommendations", headers=actor, params={"include_test_hits": True})
            rows = self.conn.execute("""
                SELECT r.movie_id FROM lightgnn.ratings r JOIN lightgnn.movies m USING (movie_id)
                WHERE r.user_id = %s AND r.model_split = 'test' AND m.item_idx IS NOT NULL
            """, (persona["movielens_user_id"],)).fetchall()
            truth = {row["movie_id"] for row in rows}
            self.assertNotIn(removed, {item["movie"]["movie_id"] for item in tested["items"]})
            self.assertEqual([item["hit"] for item in tested["items"]],
                             [item["movie"]["movie_id"] in truth if truth else None for item in tested["items"]])
            self.assertEqual(tested["test_evaluation"]["relevant_count"], len(truth))
            self.assertEqual(tested["test_evaluation"]["hits"], sum(item["hit"] is True for item in tested["items"]))
            self.assertEqual(tested["test_evaluation"]["cutoff"], 20)

    def test_benchmark_filters_and_comparison_timing(self):
        self.conn.execute("""
            INSERT INTO lightgnn.benchmark_logs
                (source, model_key, device_name, inference_latency_ms, payload)
            VALUES ('mobile_edge', 'v2_prn11', 'integration-test-device', 2.5, %s)
        """, (Jsonb({"protocol": "integration-test-protocol", "ranking": {"p50_ms": "invalid"}, "unrelated": "private"}),))

        class TransactionPool:
            def connection(inner_self):
                return nullcontext(self.conn)

        with patch.dict(self.app.dependency_overrides, {get_pool: TransactionPool}):
            data = self.get_json("evaluation/benchmarks", params={
                "source": "mobile_edge", "model_key": "v2_prn11", "device": "integration-test-device",
                "protocol": "integration-test-protocol",
            })
            self.assertEqual(data["total"], 1)
            self.assertIn("integration-test-device", data["devices"])
            self.assertEqual(data["items"][0]["inference_latency_ms"], 2.5)
            self.assertIsNone(data["items"][0]["ranking"])
            self.assertNotIn("payload", data["items"][0])
        chosen = ["v2_prn11", "00_teacher_l6", "v2_prn12", "v2_prn10"]
        for keys in (chosen[:1], chosen):
            result = self.get_json("evaluation/compare", params={"user_idx": 0, "model_key": keys})
            self.assertEqual([model["model_key"] for model in result["models"]], keys)
            self.assertEqual(len(result["overlaps"]), len(keys) * (len(keys) - 1) // 2)
            self.assertTrue(all(model["preparation_ms"] >= 0 and model["inference_ms"] >= 0 for model in result["models"]))
        self.assertEqual(self.client.get("evaluation/compare", params={"user_idx": 0, "model_key": chosen[:1] * 2}).status_code, 422)

    def test_explanation_paginates_training_edges_without_embeddings(self):
        query = {"user_idx": 0, "history_limit": 3, "include_embeddings": "false"}
        first = self.get_json("evaluation/explanation", params=query)
        second = self.get_json("evaluation/explanation", params={**query, "history_offset": 3})
        combined = self.get_json("evaluation/explanation", params={**query, "history_limit": 6})
        self.assertEqual(first["edges"] + second["edges"], combined["edges"])
        self.assertEqual(second["history_offset"], 3)
        self.assertEqual(second["history_limit"], 3)
        self.assertGreater(combined["train_interaction_count"], 6)
        self.assertEqual(combined["initial_embeddings"], [])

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

    def test_catalog_year_ranges_and_public_ordering(self):
        def page(**params):
            return self.get_json("movies", params={"page_size": 25, "has_year": True, **params})

        latest = page(sort="newest")["items"]
        self.assertTrue(all(movie["release_year"] is not None for movie in latest))
        self.assertEqual([movie["release_year"] for movie in latest],
                         sorted((movie["release_year"] for movie in latest), reverse=True))
        decade = page(sort="newest", year_min=1991, year_max=2000, genre="Sci-Fi")["items"]
        self.assertTrue(decade)
        self.assertTrue(all(1991 <= movie["release_year"] <= 2000 and "Sci-Fi" in movie["genres"] for movie in decade))

        hot = page(sort="most_rated", year_min=1951, year_max=1960)["items"]
        hot_keys = [(-movie["ml_rating_count"], -(movie["ml_avg_rating"] or 0), movie["movie_id"]) for movie in hot]
        self.assertTrue(hot_keys)
        self.assertEqual(hot_keys, sorted(hot_keys))

        for genre in (None, "Documentary"):
            with self.subTest(genre=genre):
                scored = page(sort="combined_rating", **({"genre": genre} if genre else {}))["items"]
                self.assertTrue(scored)
                self.assertTrue(all(movie["ml_rating_count"] >= 100 and movie["release_year"] is not None for movie in scored))
                keys = []
                for movie in scored:
                    movielens = movie["ml_avg_rating"] * 2
                    expected = (movielens + movie["tmdb_rating"]) / 2 if movie["tmdb_rating"] else movielens
                    self.assertAlmostEqual(movie["combined_rating"], expected)
                    keys.append((-movie["combined_rating"], -movie["ml_rating_count"], movie["movie_id"]))
                self.assertEqual(keys, sorted(keys))

    def test_catalog_cache_reuses_public_data_without_sharing_user_counts(self):
        store = {}
        redis = Mock()
        redis.get.side_effect = store.get
        redis.set.side_effect = lambda key, value, **kwargs: store.update({key: value})
        cache = CatalogCache(redis, "test")
        first, second = self.actor(), self.actor()
        self.view(first, 1, 30)
        with patch.object(self.app.state, "catalog_cache", cache):
            catalog = self.get_json("movies?sort=most_rated&page_size=2")
            self.assertEqual(self.get_json("movies?page_size=2&sort=most_rated"), catalog)
            self.assertEqual(redis.set.call_count, 1)
            self.assertEqual(redis.set.call_args.kwargs["ex"], 90)
            self.assertNotEqual(self.get_json("movies?page_size=2&sort=most_rated&page=2")["items"], catalog["items"])
            self.assertEqual(redis.set.call_count, 2)

            tuning = "me/recommendations/tuning?genres=Animation&batch=0"
            a = self.get_json(tuning, headers=first)
            b = self.get_json(tuning, headers=second)
            self.assertEqual((a["interaction_count"], b["interaction_count"]), (1, 0))
            self.assertEqual(a["candidates"], b["candidates"])
            self.assertEqual(redis.set.call_count, 3)
            self.assertNotIn(b"interaction_count", redis.set.call_args.args[1])

            redis.get.side_effect = RedisConnectionError("unavailable")
            self.assertEqual(self.get_json("movies?sort=most_rated&page_size=2"), catalog)
            before = redis.get.call_count
            self.assertEqual(self.get_json("movies?sort=most_rated&page_size=2"), catalog)
            self.assertEqual(redis.get.call_count, before)

    def test_daily_strict_mood_preserves_graph_fallback_order(self):
        class TransactionPool:
            def connection(inner_self):
                return nullcontext(self.conn)

        with patch.dict(self.app.dependency_overrides, {get_pool: TransactionPool}):
            actor = self.actor()
            tuning = "me/recommendations/tuning"
            fresh = self.get_json(tuning, headers=actor, params={"genres": ["Sci-Fi"], "batch": 0})
            self.assertEqual(fresh["interaction_count"], 0)
            self.assertEqual(len(fresh["candidates"]), 8)
            second = self.get_json(tuning, headers=actor, params={"genres": ["Sci-Fi"], "batch": fresh["next_batch"]})
            self.assertTrue({m["movie_id"] for m in fresh["candidates"]}.isdisjoint(m["movie_id"] for m in second["candidates"]))

            self.preference(actor, 1, is_favorite=True)
            narrow = self.get_json(tuning, headers=actor, params={"genres": ["Unlisted test genre"]})
            self.assertEqual((narrow["matched_count"], narrow["interaction_count"]), (0, 1))
            baseline = self.get_json("me/recommendations", headers=actor, params={"top_k": 21})
            response = self.client.post("me/recommendations", headers=actor, json={"genres": ["Unlisted test genre"]})
            self.assertEqual(response.status_code, 200, response.text)
            daily = response.json()
            self.assertEqual(daily["candidate_count"], 200)
            self.assertEqual(len(daily["items"]), 20)
            self.assertEqual(daily["reserve"]["rank"], 21)
            self.assertTrue(all(item["baseline_fill"] for item in daily["items"]))
            self.assertEqual(
                [item["movie"]["movie_id"] for item in [*daily["items"], daily["reserve"]]],
                [item["movie"]["movie_id"] for item in baseline["items"]],
            )
            self.assertEqual(daily["strategy"], "cold_start_graph")
            self.assertGreaterEqual(daily["rerank_ms"], 0)

    def test_daily_recommends_with_skipped_or_single_anchor(self):
        class TransactionPool:
            def connection(inner_self):
                return nullcontext(self.conn)

        path = "me/recommendations"
        mood = {"genres": ["Sci-Fi"], "era": "classic", "runtime": "short", "exploration": 65}
        with patch.dict(self.app.dependency_overrides, {get_pool: TransactionPool}):
            actor = self.actor()
            saved = self.client.put("me/onboarding", headers=actor, json={
                "preferred_genres": mood["genres"], "favorite_movie_ids": [],
            })
            self.assertEqual(saved.status_code, 200, saved.text)
            response = self.client.post(path, headers=actor, json={**mood, "anchor_movie_ids": []})
            self.assertEqual(response.status_code, 200, response.text)
            popular = response.json()
            self.assertEqual((popular["strategy"], popular["seed_count"]), ("popular", 0))
            self.assertEqual([item["rank"] for item in popular["items"]], list(range(1, 21)))
            self.assertTrue(all(item["matched_era"] and item["matched_runtime"] and item["matched_genres"]
                                for item in popular["items"]))
            featured = popular["items"][:5]
            rows = self.conn.execute("SELECT movie_id, overview FROM lightgnn.movie_display WHERE movie_id = ANY(%s)",
                                     ([item["movie"]["movie_id"] for item in featured],)).fetchall()
            overviews = {row["movie_id"]: row["overview"] for row in rows}
            self.assertTrue(any(overviews.values()))
            self.assertEqual([item["overview"] for item in featured], [overviews[item["movie"]["movie_id"]] for item in featured])
            self.assertTrue(all(item["overview"] is None for item in popular["items"][5:]))

            actor = self.actor()
            saved = self.client.put("me/onboarding", headers=actor, json={
                "preferred_genres": mood["genres"], "favorite_movie_ids": [1],
            })
            self.assertEqual(saved.status_code, 200, saved.text)
            for anchors in ([1], []):
                with self.subTest(anchors=anchors):
                    response = self.client.post(path, headers=actor, json={**mood, "anchor_movie_ids": anchors})
                    self.assertEqual(response.status_code, 200, response.text)
                    graph = response.json()
                    self.assertEqual((graph["strategy"], graph["seed_count"]), ("cold_start_graph", 1))
                    self.assertNotIn(1, {item["movie"]["movie_id"] for item in graph["items"]})

    def test_recommendation_run_ownership_and_snapshot_replay(self):
        class TransactionPool:
            def connection(inner_self):
                return nullcontext(self.conn)

        path = 'me/recommendation-runs'
        with patch.dict(self.app.dependency_overrides, {get_pool: TransactionPool}):
            actor, other = self.actor(), self.actor()
            self.assertEqual(self.client.get(path).status_code, 401)
            self.assertEqual(self.get_json(path, headers=actor)['total'], 0)

            fallback = self.client.post('me/recommendations', headers=actor, json={})
            self.assertEqual(fallback.status_code, 200, fallback.text)
            fallback_run = path + '/' + fallback.json()['run_id']
            self.assertEqual(self.get_json(fallback_run, headers=actor)['fallback'], 'no_seeds')

            mood = {'genres': ['Sci-Fi'], 'exploration': 70, 'anchor_movie_ids': [1]}
            response = self.client.post('me/recommendations', headers=actor, json=mood)
            self.assertEqual(response.status_code, 200, response.text)
            original = response.json()
            record_path = path + '/' + original['run_id']
            record = self.get_json(record_path, headers=actor)
            self.assertEqual(record['result'], original)
            self.assertEqual(len(record['layers']), record['model']['layers'])
            self.assertEqual(len(record['candidates']), original['candidate_count'])
            score = record['scores'][str(original['items'][0]['movie']['movie_id'])]
            self.assertAlmostEqual(score['rerank_score'], sum(score[key] for key in (
                'rank_prior', 'genre_bonus', 'era_bonus', 'runtime_bonus', 'exploration_adjustment', 'anchor_bonus',
            )))
            self.assertEqual(self.client.get(record_path, headers=other).status_code, 404)
            self.assertEqual(self.get_json(path, headers=other)['total'], 0)

            model = next(row['model_key'] for row in self.get_json('models')
                         if row['is_online_enabled'] and row['model_key'] != original['model_key'])
            body = {'model_key': model}
            self.assertEqual(self.client.post(fallback_run + '/compare', headers=actor, json=body).status_code, 409)
            self.assertEqual(self.client.post(record_path + '/compare', headers=other, json=body).status_code, 404)
            self.assertEqual(self.client.post(record_path + '/compare', headers=actor, json={'model_key': original['model_key']}).status_code, 422)
            first = self.client.post(record_path + '/compare', headers=actor, json=body)
            self.assertEqual(first.status_code, 200, first.text)
            alternate = first.json()
            self.assertEqual(alternate['context'], record['context'])
            self.assertEqual(alternate['model']['key'], model)
            self.assertIsNone(alternate['result']['run_id'])
            self.preference(actor, alternate['result']['items'][0]['movie']['movie_id'], is_hidden=True)
            self.preference(actor, 2, is_favorite=True)
            second = self.client.post(record_path + '/compare', headers=actor, json=body)
            self.assertEqual(second.status_code, 200, second.text)
            for key in ('context', 'candidates', 'scores'):
                self.assertEqual(second.json()[key], alternate[key])
            self.assertEqual(second.json()['result']['items'], alternate['result']['items'])
            self.assertEqual(self.get_json(path, headers=actor)['total'], 2)

            self.switch(actor, self.get_json('personas')[0]['app_user_id'])
            self.assertEqual(self.get_json(path, headers=actor)['total'], 0)
            self.assertEqual(self.client.get(record_path, headers=actor).status_code, 404)

    def test_home_rank_hero_material_and_persona_summaries(self):
        expected = self.conn.execute("""
            SELECT movie_id FROM lightgnn.movie_stats WHERE rating_count > 0
            ORDER BY rating_count DESC, movie_id LIMIT 20
        """).fetchall()
        top = [row["movie_id"] for row in expected]
        for limit in (10, 20, 20):
            movies = self.get_json("movies/trending", params={"limit": limit})
            self.assertEqual([movie["movie_id"] for movie in movies], top[:limit])
        self.assertEqual(self.client.get("movies/trending?limit=11").status_code, 422)

        movie = self.get_json("movies/1")
        self.assertIn("title_en", movie)
        for query in ("Toy Story", movie["title_zh"]):
            if query:
                result = self.get_json("movies", params={"q": query, "sort": "relevance", "page_size": 6})
                self.assertEqual(result["items"][0]["movie_id"], 1)
        persona = self.get_json("personas")[0]
        history = self.get_json("dataset/users/ratings", params={
            "user_id": persona["movielens_user_id"], "page_size": 1,
        })
        self.assertEqual(persona["history_summary"]["rating_count"], history["total"])
        rated = history["items"][0]
        actor = self.actor()
        self.switch(actor, persona["app_user_id"])
        path = f'me/movies/{rated["movie"]["movie_id"]}/preference'
        before = self.get_json(path, headers=actor)
        self.assertIsNone(before["rating"])
        self.assertEqual(before["baseline_rating"], rated["rating"])
        self.preference(actor, rated["movie"]["movie_id"], rating=4.5, is_hidden=True)
        after = self.get_json(path, headers=actor)
        self.assertEqual(after["baseline_rating"], rated["rating"])
        self.assertEqual(after["rating"], 4.5)
        self.assertTrue(after["is_hidden"])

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
