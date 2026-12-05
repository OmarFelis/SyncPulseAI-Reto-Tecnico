import unittest

from app.models.ingest import GitHubFile
from app.services.preprocessing import clip_patch, is_noise_file, resolve_members, resolve_modules
from scripts.seed_corepay import COREPAY


class PreprocessingTests(unittest.TestCase):
    def test_filters_known_noise_and_retains_technical_files(self):
        for filename in ("README.md", "pubspec.lock", "pnpm-lock.yaml", "docs/logo.png", "lib/entry.g.dart"):
            with self.subTest(filename=filename):
                self.assertTrue(is_noise_file(GitHubFile(filename=filename)))
        self.assertFalse(is_noise_file(GitHubFile(filename="docs/openapi.yaml")))
        self.assertFalse(is_noise_file(GitHubFile(filename="src/payments.py")))
        self.assertTrue(is_noise_file(GitHubFile(filename="src/schema.py", is_generated=True)))

    def test_renaming_a_technical_file_to_documentation_retains_the_change(self):
        file = GitHubFile(filename="docs/contract.md", previous_filename="src/contracts.py", status="renamed")
        self.assertFalse(is_noise_file(file))

    def test_patch_retains_the_first_150_lines_verbatim(self):
        lines = [f"+line {number}\r\n" for number in range(160)]
        self.assertEqual(clip_patch("".join(lines)), "".join(lines[:150]))
        self.assertEqual(clip_patch("last line"), "last line")
        self.assertIsNone(clip_patch(None))

    def test_members_resolve_by_alias_email_and_github_handle(self):
        people = ["Elena", "SOFIA@corepay.example", "Sofía", "Invitado"]
        self.assertEqual(resolve_members(COREPAY, people), (["elena", "sofia"], ["Invitado"]))
        self.assertEqual(resolve_members(COREPAY, ["@COREPAY-CARLOS"], github=True), (["carlos"], []))

    def test_path_matching_uses_a_directory_boundary(self):
        modules = [module.model_copy(update={"path_prefixes": ["src/"]}) for module in COREPAY.modules]
        topology = COREPAY.model_copy(update={"modules": modules})
        self.assertEqual(resolve_modules(topology, "CorePay/Payments-Api", ["src/payment.py"]), ["payments-api"])
        self.assertEqual(resolve_modules(topology, "corepay/payments-api", ["src-backup/payment.py"]), [])
