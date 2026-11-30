"""Gates locais de admissão antes da validação remota."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import sys
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
from wan_gateway import ATTEMPTS, BUDGET, MARGIN, Ledger, PublicHTTPS, atomic, origin_host


class Guard(unittest.TestCase):
    def test_unarmed_and_durable(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            ledger = Ledger(root)
            self.assertIsNone(ledger.admit())
            now = time.time()
            atomic(root/"lease.json", {"id":"test", "opened":now, "deadline":now+720})
            reserved = ledger.admit()
            self.assertGreater(reserved, 0)
            self.assertIsNone(Ledger(root).admit())  # Crash antes da baixa bloqueia esta janela.
            ledger.finish(reserved, 512, 200)
            loaded = Ledger(root).status()
            self.assertEqual(loaded["attempts"], 1)
            self.assertEqual(loaded["bytes"], 512+MARGIN)
            ledger.state["attempts"] = ATTEMPTS
            ledger.state["next"] = 0
            self.assertIsNone(ledger.admit())
            ledger.state.update(attempts=1, bytes=BUDGET)
            self.assertIsNone(ledger.admit())

    def test_exact_https_authority(self):
        self.assertEqual(origin_host("https://origin.example.org"),"origin.example.org")
        for value in ("http://origin.example.org","https://u@x.com","https://x.com/path","https://x.com:444"):
            with self.assertRaises(ValueError):
                origin_host(value)

    def test_resolver_has_deadline_and_excludes_private_addresses(self):
        origin = PublicHTTPS("origin.example.org")
        origin.deadline = time.monotonic() + 1
        with patch("wan_gateway.socket.getaddrinfo",
                   return_value=[(0, 0, 0, "", ("127.0.0.1", 443))]):
            with self.assertRaisesRegex(OSError, "DNS fora"):
                origin.resolve()
        origin.resolver.join(timeout=1)
        origin.deadline = time.monotonic() + .03
        def unavailable(*unused):
            time.sleep(.15)
            raise OSError("DNS de teste indisponível.")

        with patch("wan_gateway.socket.getaddrinfo", side_effect=unavailable):
            with self.assertRaisesRegex(TimeoutError, "Prazo da resolução"):
                origin.resolve()
            with self.assertRaisesRegex(TimeoutError, "anterior"):
                origin.resolve()
            origin.resolver.join(timeout=1)


if __name__ == "__main__":
    unittest.main()
