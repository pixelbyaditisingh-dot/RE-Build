import shutil
import tempfile
import unittest
from pathlib import Path
from pydantic import ValidationError

from app.main import app, health_check
from app.api.projects import create_project, get_project, list_projects
from app.models.project import ProjectCreate, ProjectResponse, ProjectSummary
from app.services.project_store import ProjectStore


class TestBackendFoundation(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.test_file = Path(self.test_dir) / "projects_test.json"
        self.store = ProjectStore(file_path=self.test_file)

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_health_endpoint(self):
        """Verify health_check returns 200 format with sanitized config status."""
        data = health_check()
        self.assertEqual(data["status"], "healthy")
        self.assertEqual(data["service"], "RE:BUILD API")
        self.assertIn("gemini_configured", data)
        self.assertIn("gemini_model", data)
        # Ensure no secrets or API keys are leaked
        self.assertNotIn("api_key", data)
        self.assertNotIn("key", data)

    def test_docs_and_openapi(self):
        """Verify OpenAPI schema contains expected route paths."""
        schema = app.openapi()
        self.assertEqual(schema["info"]["title"], "RE:BUILD API")
        self.assertIn("/api/health", schema["paths"])
        self.assertIn("/api/projects", schema["paths"])
        self.assertIn("/api/projects/{project_id}", schema["paths"])

    def test_project_model_validation(self):
        """Verify ProjectCreate and response serialization."""
        # Valid minimal project
        proj = ProjectCreate(project_name="Pneumatic Actuator")
        self.assertEqual(proj.project_name, "Pneumatic Actuator")
        self.assertIsNone(proj.engineering_domain)
        self.assertIsNone(proj.budget)

        # Invalid empty name should fail validation
        with self.assertRaises(ValidationError):
            ProjectCreate(project_name="")

        # Invalid negative budget should fail validation
        with self.assertRaises(ValidationError):
            ProjectCreate(project_name="Actuator", budget=-100.0)

    def test_project_store_persistence(self):
        """Test project creation, listing, retrieval, and JSON persistence."""
        # Create project
        created = self.store.create(ProjectCreate(
            project_name="High-Torque BLDC Motor",
            engineering_domain="Electrical & Mechanical",
            budget=12500.0,
        ))
        self.assertIsNotNone(created.project_id)
        self.assertEqual(created.status, "draft")

        # Retrieve by ID
        retrieved = self.store.get_by_id(created.project_id)
        self.assertIsNotNone(retrieved)
        self.assertEqual(retrieved.project_name, "High-Torque BLDC Motor")

        # List all
        summaries = self.store.list_all()
        self.assertEqual(len(summaries), 1)
        self.assertEqual(summaries[0].project_name, "High-Torque BLDC Motor")

        # Verify JSON file on disk exists and contains data
        self.assertTrue(self.test_file.exists())
        reloaded_store = ProjectStore(file_path=self.test_file)
        self.assertIsNotNone(reloaded_store.get_by_id(created.project_id))

    def test_projects_api_handlers(self):
        """Test creating and retrieving projects via project endpoints."""
        payload = ProjectCreate(
            project_name="Titanium Exoskeleton Joint",
            engineering_domain="Biomechanics",
            budget=50000.0,
        )
        created_data = create_project(payload)
        project_id = created_data.project_id
        self.assertEqual(created_data.project_name, "Titanium Exoskeleton Joint")

        # Get project
        get_res = get_project(project_id)
        self.assertEqual(get_res.project_id, project_id)

        # List projects
        all_projects = list_projects()
        self.assertTrue(any(p.project_id == project_id for p in all_projects))


if __name__ == "__main__":
    unittest.main()
