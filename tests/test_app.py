import os
import tempfile
import unittest

from app import create_app


class PlatformTests(unittest.TestCase):
    def setUp(self):
        fd, self.db_path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.client = create_app(db_path=self.db_path, secret_key="test").test_client()

    def tearDown(self):
        os.remove(self.db_path)

    def register(self, email="ana@example.com", password="secret123"):
        return self.client.post("/api/register", json={"name": "Ana", "email": email, "password": password})

    def course_by_title(self, title):
        return next(c for c in self.client.get("/api/courses").get_json() if c["title"] == title)

    def videos_of(self, course_id):
        return self.client.get(f"/api/courses/{course_id}/videos").get_json()

    def watch(self, course_id, video_id, watched=True):
        return self.client.post(
            f"/api/courses/{course_id}/videos/{video_id}/watched", json={"watched": watched}
        )

    def test_catalogue_is_seeded_and_searchable(self):
        courses = self.client.get("/api/courses").get_json()
        self.assertGreaterEqual(len(courses), 5)
        hits = self.client.get("/api/courses?q=docker").get_json()
        self.assertEqual([c["title"] for c in hits], ["Docker & Deployment"])

    def test_every_course_has_three_videos(self):
        for course in self.client.get("/api/courses").get_json():
            with self.subTest(course=course["title"]):
                self.assertEqual(course["video_count"], 3)
                videos = self.videos_of(course["id"])
                self.assertEqual([v["position"] for v in videos], [1, 2, 3])
                self.assertTrue(all(len(v["youtube_id"]) == 11 for v in videos))

    def test_unknown_course_videos_404(self):
        self.assertEqual(self.client.get("/api/courses/99999/videos").status_code, 404)

    def test_register_sets_session_and_me_works(self):
        self.assertEqual(self.register().status_code, 201)
        self.assertEqual(self.client.get("/api/me").get_json()["email"], "ana@example.com")

    def test_register_validation_and_duplicates(self):
        self.assertEqual(self.register(password="short").status_code, 400)
        self.assertEqual(self.register(email="not-an-email").status_code, 400)
        self.assertEqual(self.register().status_code, 201)
        self.client.post("/api/logout")
        self.assertEqual(self.register().status_code, 409)

    def test_login_and_wrong_password(self):
        self.register()
        self.client.post("/api/logout")
        self.assertEqual(
            self.client.post("/api/login", json={"email": "ANA@example.com", "password": "wrong-pass"}).status_code,
            401,
        )
        self.assertEqual(
            self.client.post("/api/login", json={"email": "ana@example.com", "password": "secret123"}).status_code,
            200,
        )

    def test_protected_routes_require_login(self):
        course_id = self.course_by_title("Intro to SQL")["id"]
        video_id = self.videos_of(course_id)[0]["id"]
        self.assertEqual(self.client.post(f"/api/courses/{course_id}/enroll").status_code, 401)
        self.assertEqual(self.client.get("/api/dashboard").status_code, 401)
        self.assertEqual(self.watch(course_id, video_id).status_code, 401)

    def test_watching_all_videos_completes_course(self):
        self.register()
        course_id = self.course_by_title("REST APIs with Flask")["id"]
        videos = self.videos_of(course_id)
        self.assertEqual(self.client.post(f"/api/courses/{course_id}/enroll").status_code, 201)

        self.assertEqual(self.watch(course_id, videos[0]["id"]).get_json()["progress"], 33)
        self.assertEqual(self.watch(course_id, videos[1]["id"]).get_json()["progress"], 67)
        last = self.watch(course_id, videos[2]["id"]).get_json()
        self.assertEqual(last["progress"], 100)

        dash = self.client.get("/api/dashboard").get_json()
        self.assertEqual(dash["courses"][0]["progress"], 100)
        self.assertTrue(all(v["watched"] for v in dash["courses"][0]["videos"]))
        self.assertEqual(dash["average_progress"], 100)

    def test_unmarking_a_video_lowers_progress(self):
        self.register()
        course_id = self.course_by_title("Intro to SQL")["id"]
        videos = self.videos_of(course_id)
        self.client.post(f"/api/courses/{course_id}/enroll")
        for v in videos:
            self.watch(course_id, v["id"])
        self.assertEqual(self.watch(course_id, videos[2]["id"], watched=False).get_json()["progress"], 67)

    def test_marking_same_video_twice_does_not_double_count(self):
        self.register()
        course_id = self.course_by_title("Intro to SQL")["id"]
        video_id = self.videos_of(course_id)[0]["id"]
        self.client.post(f"/api/courses/{course_id}/enroll")
        self.watch(course_id, video_id)
        self.assertEqual(self.watch(course_id, video_id).get_json()["progress"], 33)

    def test_watching_requires_enrollment(self):
        self.register()
        course_id = self.course_by_title("Intro to SQL")["id"]
        video_id = self.videos_of(course_id)[0]["id"]
        self.assertEqual(self.watch(course_id, video_id).status_code, 404)

    def test_video_must_belong_to_course(self):
        self.register()
        sql_id = self.course_by_title("Intro to SQL")["id"]
        docker_video = self.videos_of(self.course_by_title("Docker & Deployment")["id"])[0]["id"]
        self.client.post(f"/api/courses/{sql_id}/enroll")
        self.assertEqual(self.watch(sql_id, docker_video).status_code, 404)

    def test_watched_must_be_boolean(self):
        self.register()
        course_id = self.course_by_title("Intro to SQL")["id"]
        video_id = self.videos_of(course_id)[0]["id"]
        self.client.post(f"/api/courses/{course_id}/enroll")
        for bad in ("yes", 1, None):
            with self.subTest(value=bad):
                resp = self.client.post(
                    f"/api/courses/{course_id}/videos/{video_id}/watched", json={"watched": bad}
                )
                self.assertEqual(resp.status_code, 400)

    def test_enroll_twice_and_unknown_course(self):
        self.register()
        course_id = self.course_by_title("Intro to SQL")["id"]
        self.assertEqual(self.client.post(f"/api/courses/{course_id}/enroll").status_code, 201)
        self.assertEqual(self.client.post(f"/api/courses/{course_id}/enroll").status_code, 409)
        self.assertEqual(self.client.post("/api/courses/99999/enroll").status_code, 404)

    def test_progress_is_per_user(self):
        self.register()
        course_id = self.course_by_title("Intro to SQL")["id"]
        video_id = self.videos_of(course_id)[0]["id"]
        self.client.post(f"/api/courses/{course_id}/enroll")
        self.watch(course_id, video_id)
        self.client.post("/api/logout")
        self.register(email="ben@example.com")
        self.assertEqual(self.client.get("/api/dashboard").get_json()["courses"], [])
        self.client.post(f"/api/courses/{course_id}/enroll")
        dash = self.client.get("/api/dashboard").get_json()
        self.assertEqual(dash["courses"][0]["progress"], 0)
        self.assertFalse(any(v["watched"] for v in dash["courses"][0]["videos"]))

    def test_index_and_health(self):
        self.assertEqual(self.client.get("/health").get_json(), {"status": "ok"})
        resp = self.client.get("/")
        self.assertIn(b"LearnHub", resp.data)
        resp.close()


if __name__ == "__main__":
    unittest.main()
