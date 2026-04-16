import unittest
from unittest import mock

from rchop_pipeline.semhash_compat import DEFAULT_SEMHASH_MODEL, load_semhash_static_model


class SemhashCompatTests(unittest.TestCase):
    def test_load_semhash_static_model_uses_snapshot_then_local_path(self):
        fake_snapshot_path = r"C:\hf-cache\minishlab__potion-base-8M"

        with mock.patch("rchop.semhash_compat.snapshot_download", return_value=fake_snapshot_path) as snapshot_mock:
            with mock.patch("rchop.semhash_compat.StaticModel.from_pretrained", return_value="MODEL") as load_mock:
                model = load_semhash_static_model()

        self.assertEqual(model, "MODEL")
        snapshot_mock.assert_called_once_with(DEFAULT_SEMHASH_MODEL, repo_type="model")
        load_mock.assert_called_once_with(fake_snapshot_path, force_download=False)


if __name__ == "__main__":
    unittest.main()
