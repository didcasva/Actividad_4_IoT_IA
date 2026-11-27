"""Pruebas aisladas; no publican a AWS ni envian a Discord."""
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch, MagicMock
import io
import json
import os

source = Path(__file__).resolve().parents[1]/"lambda/alarm_notifier.py"
spec = importlib.util.spec_from_file_location("alarm_notifier", source)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class Decisions(unittest.TestCase):
    def setUp(self):
        self.alarm = {"data_valid": True, "active": True, "episode_id": "boot-0-1"}
        self.now = 1800000000000

    def test_distinct_episode_alerts(self):
        self.assertEqual(module.decide({}, self.alarm, self.now, self.now), "alert")

    def test_qos_duplicate_and_delivered_episode_do_not_resend(self):
        previous = self.alarm | {"published_at_ms": self.now, "delivery_status": "sent"}
        self.assertEqual(module.decide(previous, self.alarm, self.now, self.now), "duplicate_or_old")
        self.assertEqual(module.decide(previous, self.alarm, self.now+10000, self.now+10000), "already_handled")

    def test_stale_model_never_recovers(self):
        self.alarm.update(active=False, data_valid=False)
        self.assertEqual(module.decide({"alerted_episode": "boot-0-1"}, self.alarm, self.now, self.now), "invalid_data")

    def test_confirmed_recovery_only_for_delivered_alert(self):
        self.alarm["active"] = False
        self.assertEqual(module.decide({}, self.alarm, self.now, self.now), "no_alert_to_recover")
        self.assertEqual(module.decide({"alerted_episode": "boot-0-1"}, self.alarm, self.now, self.now), "recovery")

    def test_reboot_does_not_bypass_cooldown(self):
        self.assertEqual(module.decide({"last_alert_at_ms": self.now-10000}, self.alarm, self.now, self.now), "cooldown")

    def test_unknown_delivery_is_not_blindly_retried(self):
        previous = self.alarm | {"delivery_status": "unknown"}
        self.assertEqual(module.decide(previous, self.alarm, self.now, self.now), "already_handled")

    def test_external_rate_limit_retries_are_bounded(self):
        previous = self.alarm | {"delivery_status": "retryable", "attempts": 3}
        self.assertEqual(module.decide(previous, self.alarm, self.now, self.now), "retry_limited")

    def test_webhook_destination_is_restricted(self):
        with self.assertRaises(ValueError):
            module.webhook_url("https://untrusted.invalid/api/webhooks/1/"+"a"*40)


class VisualMessages(unittest.TestCase):
    def setUp(self):
        self.event = {"published_at_ms": 1795795200000, "temperature": 29.8, "humidity": 72,
                      "environment": {"valid": True, "label": "atipico"},
                      "motion": {"valid": True, "label": "reposo", "confidence": .996},
                      "image": {"valid": True, "label": "Ampolla"}}

    def alarm(self, name):
        return {"name": name, "trigger_value": 1.28 if name == "ambiente_atipico" else .602,
                "required_samples": {"ambiente_atipico": 3, "agitacion": 4, "ampolla_rota": 2}[name],
                "episode_id": "private-episode"}

    def test_all_models_get_alert_and_recovery_cards_with_correct_colors(self):
        for name in module.NAMES:
            for action in ("alert", "recovery"):
                with self.subTest(name=name, action=action):
                    payload = module.message(self.alarm(name), self.event, action)
                    embed = payload["embeds"][0]
                    self.assertEqual(embed["color"], module.ALERT_COLOR if action == "alert" else module.RECOVERY_COLOR)
                    self.assertIn("Alerta" if action == "alert" else "Recuperación", embed["title"])
                    self.assertLessEqual(len(embed["fields"]), 25)
                    self.assertLessEqual(len(embed["title"]), 256)
                    self.assertLess(sum(len(f["name"])+len(f["value"]) for f in embed["fields"])+len(embed["title"])+len(embed["description"])+len(embed["footer"]["text"]), 6000)
                    self.assertTrue(embed["timestamp"].endswith("Z"))
                    self.assertNotIn("private-episode", json.dumps(payload))

    def test_motion_trigger_is_not_replaced_by_current_confidence(self):
        card = module.message(self.alarm("agitacion"), self.event, "alert")["embeds"][0]
        fields = {field["name"]: field["value"] for field in card["fields"]}
        self.assertEqual(fields["📳 Confianza al activar"], "**60,2 %**")
        self.assertEqual(fields["🧭 Movimiento ahora"], "Reposo")

    def test_environment_index_is_not_presented_as_a_probability(self):
        card = module.message(self.alarm("ambiente_atipico"), self.event, "alert")["embeds"][0]
        fields = {field["name"]: field["value"] for field in card["fields"]}
        self.assertEqual(fields["📈 Índice al activar"], "**1,28**")
        self.assertEqual(fields["🌡️ Temperatura actual"], "**29,8 °C**")

    def test_missing_values_and_invalid_predictions_are_not_made_normal(self):
        self.event.update(temperature=None, humidity=None, image={"valid": False, "label": "Ampolla"})
        self.assertEqual(module.metric(None), "Sin dato")
        self.assertEqual(module.metric(float("nan")), "Sin dato")
        card = module.message(self.alarm("ampolla_rota"), self.event, "recovery")["embeds"][0]
        self.assertEqual(card["fields"][1]["value"], "Sin dato actual")

    def test_preview_is_explicitly_marked(self):
        card = module.message(self.alarm("ambiente_atipico"), self.event, "alert", preview=True)["embeds"][0]
        self.assertIn("Vista previa", card["title"])
        self.assertIn("no es una alarma nueva", card["description"])

    def test_confirmation_counts_from_api_floats_remain_whole_readings(self):
        alarm = self.alarm("ambiente_atipico")
        alarm["required_samples"] = 3.0
        card = module.message(alarm, self.event, "alert")["embeds"][0]
        self.assertEqual(next(f["value"] for f in card["fields"] if f["name"] == "🛡️ Confirmación"), "3 lecturas consecutivas")
        alarm["required_samples"] = 3.5
        card = module.message(alarm, self.event, "alert")["embeds"][0]
        self.assertEqual(next(f["value"] for f in card["fields"] if f["name"] == "🛡️ Confirmación"), "Sin dato de confirmación")

    def test_transport_supports_cards_and_legacy_text_without_mentions(self):
        for content in ("Prueba de conexión", module.message(self.alarm("agitacion"), self.event, "alert")):
            reply = io.BytesIO(b'{"id":"42","channel_id":"7"}')
            reply.status = 200
            opener = MagicMock()
            opener.open.return_value = reply
            with patch.dict(os.environ, {"DISCORD_WEBHOOK_URL": "https://discord.com/api/webhooks/1/"+"x"*40}), patch.object(module, "build_opener", return_value=opener):
                result = module.send_discord(content)
            self.assertEqual(result["delivery_status"], "sent")
            payload = json.loads(opener.open.call_args.args[0].data)
            self.assertEqual(payload["allowed_mentions"], {"parse": []})
            self.assertIn("content" if isinstance(content, str) else "embeds", payload)


if __name__ == "__main__":
    unittest.main()
