import tempfile
import unittest
from pathlib import Path

from maddie import config, personality

ROOT = Path(__file__).resolve().parent.parent


class ConfigTests(unittest.TestCase):
    def test_project_path_normalizes_windows_separators(self):
        root = Path(tempfile.gettempdir()).resolve() / "meddie"
        path = config.project_path(root, r"data\conversas", "chats.dir")
        self.assertEqual(path, root / "data" / "conversas")

    def test_project_path_rejects_windows_traversal_and_absolute_paths(self):
        for value in (r"..\fora.json", r"C:\fora.json", "C:/fora.json"):
            with self.subTest(value=value), self.assertRaises(config.ConfigError):
                config.project_path("/tmp/meddie", value, "base_memory.file")

    def test_project_config_loads_with_required_values(self):
        cfg = config.load(ROOT / "config.json")
        self.assertEqual(cfg.host, "127.0.0.1")   # só loopback
        self.assertFalse(cfg.think)
        self.assertNotIn("cloud", cfg.model)
        d = config.Config()                       # padrões da 0.4
        self.assertEqual((d.model, d.num_ctx, d.num_predict, d.memory_max_tokens),
                         ("qwen3.5:4b", 16384, 768, 11600))

    def test_defaults_when_fields_missing(self):
        cfg = config.from_dict({})
        self.assertEqual(cfg.model, "qwen3.5:4b")
        self.assertEqual(cfg, config.Config())
        # O config.json do projeto guarda as preferências do usuário (tema, memória permanente,
        # perfil...), então não precisa ser igual ao padrão: só precisa carregar e ser válido.
        config.load(ROOT / "config.json")

    def test_memory_budget_must_fit_context(self):
        with self.assertRaises(config.ConfigError):
            config.from_dict({"model": {"num_ctx": 4096, "num_predict": 512}, "memory": {"max_tokens": 3600}})
        with self.assertRaises(config.ConfigError):
            config.from_dict({"memory": {"trim_ratio": 0}})

    def test_unlimited_response_budget_roundtrips_and_reserves_context(self):
        cfg = config.from_dict({"model": {"num_predict": -1}})
        self.assertEqual(cfg.model_options()["num_predict"], -1)
        self.assertEqual(config.from_dict(config.to_dict(cfg)).num_predict, -1)

        with self.assertRaises(config.ConfigError):
            config.replace(cfg, num_predict=-2)
        with self.assertRaises(config.ConfigError):
            config.replace(cfg, memory_max_tokens=16000)

    def test_rejects_non_loopback_host(self):
        for host in ("0.0.0.0", "192.168.0.10", "api.exemplo.com"):
            with self.subTest(host=host), self.assertRaises(config.ConfigError):
                config.from_dict({"ollama": {"host": host}})

    def test_rejects_cloud_models(self):
        for name in ("gpt-oss:120b-cloud", "qwen3-coder:480b-cloud", "algum:cloud"):
            with self.subTest(name=name), self.assertRaises(config.ConfigError):
                config.from_dict({"model": {"name": name}})

    def test_rejects_invalid_numbers(self):
        with self.assertRaises(config.ConfigError):
            config.from_dict({"model": {"num_ctx": "abc"}})
        with self.assertRaises(config.ConfigError):
            config.from_dict({"model": {"num_ctx": 512, "num_predict": 512}})
        with self.assertRaises(config.ConfigError):
            config.from_dict({"memory": {"max_tokens": 0}})

    def test_malformed_json(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "config.json"
            p.write_text("{ isto não é json", encoding="utf-8")
            with self.assertRaises(config.ConfigError):
                config.load(p)


class PersonalityTests(unittest.TestCase):
    def test_project_persona_defines_identity(self):
        text = personality.load_persona(ROOT / "persona.md")
        self.assertIn("Meddie", text)
        self.assertIn("português brasileiro", text)

    def test_missing_or_empty_persona(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(personality.PersonalityError):
                personality.load_persona(Path(d) / "nao_existe.md")
            empty = Path(d) / "vazio.md"
            empty.write_text("  \n", encoding="utf-8")
            with self.assertRaises(personality.PersonalityError):
                personality.load_persona(empty)


if __name__ == "__main__":
    unittest.main()
