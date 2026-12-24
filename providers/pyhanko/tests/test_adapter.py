"""Provider tests for the pyhanko adapter."""
import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import adapter  # noqa: E402
from pyhanko.pdf_utils import generic
from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
from pyhanko.pdf_utils.reader import PdfFileReader
from pyhanko.pdf_utils.writer import copy_into_new_writer
from pyhanko.sign import fields, signers
from pyhanko.sign.timestamps import DummyTimeStamper, HTTPTimeStamper

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
ADAPTER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "adapter.py")
SAMPLE = os.path.join(ROOT, "conformance", "fixtures", "document", "sample.pdf")
SIGNER_NAME = "CreativeWorkshop Local Signer"


def _write(path, data):
    with open(path, "wb") as f:
        f.write(data)


def _make_pki(directory):
    """Create a throwaway root CA, a signer certificate, and matching keys for tests."""
    now = datetime.datetime.now(datetime.timezone.utc)
    ca_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    ca_name = x509.Name([
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Test Org"),
        x509.NameAttribute(NameOID.COMMON_NAME, "Test Root CA"),
    ])
    ca_ski = x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key())
    ca_cert = (
        x509.CertificateBuilder()
        .subject_name(ca_name).issuer_name(ca_name).public_key(ca_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(days=30))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(ca_ski, critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_subject_key_identifier(ca_ski), critical=False)
        .add_extension(x509.KeyUsage(
            digital_signature=False, content_commitment=False, key_encipherment=False,
            data_encipherment=False, key_agreement=False, key_cert_sign=True, crl_sign=True,
            encipher_only=False, decipher_only=False), critical=True)
        .sign(ca_key, hashes.SHA256())
    )

    leaf_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    leaf_name = x509.Name([
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Test Org"),
        x509.NameAttribute(NameOID.COMMON_NAME, "Alice Signer"),
    ])
    leaf_ski = x509.SubjectKeyIdentifier.from_public_key(leaf_key.public_key())
    leaf_cert = (
        x509.CertificateBuilder()
        .subject_name(leaf_name).issuer_name(ca_name).public_key(leaf_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(days=30))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(leaf_ski, critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_subject_key_identifier(ca_ski), critical=False)
        .add_extension(x509.KeyUsage(
            digital_signature=True, content_commitment=True, key_encipherment=False,
            data_encipherment=False, key_agreement=False, key_cert_sign=False, crl_sign=False,
            encipher_only=False, decipher_only=False), critical=True)
        .sign(ca_key, hashes.SHA256())
    )

    ca_pem = ca_cert.public_bytes(serialization.Encoding.PEM)
    leaf_pem = leaf_cert.public_bytes(serialization.Encoding.PEM)
    paths = {
        "ca": os.path.join(directory, "ca.pem"),
        "leaf": os.path.join(directory, "leaf.pem"),
        "bundle": os.path.join(directory, "bundle.pem"),
        "key": os.path.join(directory, "key.pem"),
        "enc_key": os.path.join(directory, "enc_key.pem"),
        "other_key": os.path.join(directory, "other_key.pem"),
        "leaf_sha256": leaf_cert.fingerprint(hashes.SHA256()).hex(),
    }
    _write(paths["ca"], ca_pem)
    _write(paths["leaf"], leaf_pem)
    _write(paths["bundle"], leaf_pem + ca_pem)
    _write(paths["key"], leaf_key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    _write(paths["enc_key"], leaf_key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
        serialization.BestAvailableEncryption(b"s3cret")))
    other_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    _write(paths["other_key"], other_key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    return paths


class PyhankoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="cw-pyhanko-test-")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def invoke(self, cap, settings=None, document=SAMPLE):
        out_dir = tempfile.mkdtemp(dir=self.tmp)
        return adapter.invoke({
            "capability": cap, "settings": settings or {},
            "inputs": {"document": {"path": document, "format": "pdf"}}, "output_dir": out_dir,
        })

    def verify(self, document, settings=None):
        output = self.invoke("document.sign.verify@1", settings=settings, document=document)["outputs"]["report"]
        with open(output["path"], encoding="utf-8") as f:
            return output, json.load(f)

    def assert_error(self, cap, settings, document, code, fragment=""):
        with self.assertRaises(adapter.ProviderError) as ctx:
            self.invoke(cap, settings, document)
        err = ctx.exception
        self.assertEqual(err.code, code)
        if fragment:
            self.assertIn(fragment, str(err))
        self.assertTrue(err.fix)

    def test_describe_lists_bindings(self):
        res = adapter.describe({})
        self.assertEqual(res["provider"], "pyhanko")
        self.assertEqual(res["upstream_version"], "0.38.2")
        self.assertEqual(res["bindings"], ["document.sign.apply@1", "document.sign.verify@1"])

    def test_verify_unsigned_pdf(self):
        output, report = self.verify(SAMPLE)
        self.assertEqual(output["format"], "json")
        self.assertFalse(report["signed"])
        self.assertEqual(report["signature_count"], 0)
        self.assertEqual(report["status"], "unsigned")
        self.assertEqual(report["summary"], "unsigned")
        self.assertFalse(report["valid"])
        self.assertFalse(report["intact"])
        self.assertFalse(report["trusted"])
        self.assertEqual(report["trust_anchors"], 0)
        self.assertEqual(report["signatures"], [])
        self.assertEqual(output["props"], {"signed": False, "signature_count": 0, "valid": False,
                                           "trusted": False, "status": "unsigned"})

    def test_sign_with_ephemeral_certificate_then_verify(self):
        output = self.invoke("document.sign.apply@1")["outputs"]["document"]
        self.assertEqual(output["format"], "pdf")
        self.assertEqual(output["props"]["field_name"], "Signature")
        self.assertEqual(output["props"]["signer"], SIGNER_NAME)
        self.assertEqual(output["props"]["digest_algorithm"], "sha256")
        self.assertTrue(output["props"]["ephemeral_cert"])
        self.assertEqual(output["props"]["bytes"], os.path.getsize(output["path"]))
        self.assertGreater(output["props"]["bytes"], os.path.getsize(SAMPLE))
        with open(output["path"], "rb") as f:
            self.assertEqual(f.read(5), b"%PDF-")

        rep_out, report = self.verify(output["path"])
        self.assertTrue(report["signed"])
        self.assertEqual(report["signature_count"], 1)
        self.assertTrue(report["valid"])
        self.assertTrue(report["intact"])
        self.assertFalse(report["trusted"])
        self.assertEqual(report["status"], "untrusted")
        self.assertEqual(report["summary"], "signed, intact, untrusted")
        self.assertEqual(report["trust_anchors"], 0)
        self.assertEqual(rep_out["props"]["signature_count"], 1)

        sig = report["signatures"][0]
        self.assertEqual(sig["field_name"], "Signature")
        self.assertEqual(sig["signer_name"], SIGNER_NAME)
        self.assertEqual(sig["organization"], "CreativeWorkshop")
        self.assertIn("CreativeWorkshop Local Root CA", sig["issuer"])
        self.assertEqual(len(sig["certificate_sha256"]), 64)
        self.assertEqual(sig["digest_algorithm"], "sha256")
        self.assertEqual(sig["signature_mechanism"], "sha256_rsa")
        self.assertEqual(sig["reason"], "")
        self.assertEqual(sig["location"], "")
        self.assertTrue(sig["intact"])
        self.assertTrue(sig["valid"])
        self.assertFalse(sig["trusted"])
        self.assertFalse(sig["revoked"])
        self.assertEqual(sig["coverage"], "entire_file")
        self.assertEqual(sig["modification_level"], "none")
        self.assertTrue(sig["docmdp_ok"])
        self.assertEqual(sig["trust_problem"], "no_certificate_chain_found")
        self.assertEqual(sig["trust_chain"], [])
        self.assertEqual(sig["summary"], "INTACT:UNTRUSTED,UNTOUCHED")
        self.assertEqual(sig["status"], "untrusted")
        self.assertTrue(sig["signing_time"].startswith("20"))

    def test_custom_credentials_trust_and_tamper_detection(self):
        pki = _make_pki(self.tmp)
        settings = {"cert_path": pki["leaf"], "key_path": pki["key"], "field_name": "Approval",
                    "reason": "Approved", "location": "Berlin", "digest": "sha512"}
        output = self.invoke("document.sign.apply@1", settings)["outputs"]["document"]
        self.assertEqual(output["props"]["signer"], "Alice Signer")
        self.assertFalse(output["props"]["ephemeral_cert"])
        self.assertEqual(output["props"]["digest_algorithm"], "sha512")
        signed = output["path"]

        _, untrusted = self.verify(signed)
        self.assertEqual(untrusted["status"], "untrusted")
        sig = untrusted["signatures"][0]
        self.assertEqual(sig["signer_name"], "Alice Signer")
        self.assertEqual(sig["organization"], "Test Org")
        self.assertIn("Test Root CA", sig["issuer"])
        self.assertEqual(sig["reason"], "Approved")
        self.assertEqual(sig["location"], "Berlin")
        self.assertEqual(sig["digest_algorithm"], "sha512")
        self.assertEqual(sig["signature_mechanism"], "sha512_rsa")
        self.assertEqual(sig["certificate_sha256"], pki["leaf_sha256"])
        self.assertFalse(sig["trusted"])
        self.assertEqual(sig["trust_problem"], "no_certificate_chain_found")

        out, trusted = self.verify(signed, {"trust_path": pki["ca"]})
        self.assertEqual(trusted["status"], "trusted")
        self.assertEqual(trusted["summary"], "signed, intact, trusted")
        self.assertTrue(trusted["valid"])
        self.assertTrue(trusted["trusted"])
        self.assertEqual(trusted["trust_anchors"], 1)
        self.assertEqual(out["props"]["status"], "trusted")
        sig = trusted["signatures"][0]
        self.assertTrue(sig["trusted"])
        self.assertEqual(sig["trust_problem"], "")
        self.assertEqual(sig["summary"], "INTACT:TRUSTED,UNTOUCHED")
        self.assertEqual(sig["status"], "trusted")
        self.assertEqual(len(sig["trust_chain"]), 2)
        self.assertIn("Test Root CA", " | ".join(sig["trust_chain"]))
        self.assertIn("Alice Signer", " | ".join(sig["trust_chain"]))

        with open(signed, "rb") as f:
            data = f.read()
        marker = b"CreativeWorkshop"
        index = data.find(marker)
        self.assertGreater(index, 0)
        tampered = os.path.join(self.tmp, "tampered.pdf")
        _write(tampered, data[:index] + b"CreativeWorkshoq" + data[index + len(marker):])
        _, report = self.verify(tampered, {"trust_path": pki["ca"]})
        self.assertEqual(report["status"], "invalid")
        self.assertEqual(report["summary"], "signed, invalid")
        self.assertTrue(report["signed"])
        self.assertFalse(report["intact"])
        self.assertFalse(report["valid"])
        self.assertFalse(report["trusted"])
        bad_sig = report["signatures"][0]
        self.assertEqual(bad_sig["field_name"], "Approval")
        self.assertFalse(bad_sig["intact"])
        self.assertFalse(bad_sig["valid"])
        self.assertFalse(bad_sig["trusted"])
        self.assertEqual(bad_sig["status"], "invalid")
        self.assertEqual(bad_sig["summary"], "INVALID")

    def test_trusted_signer_does_not_approve_a_later_page_layout_change(self):
        pki = _make_pki(self.tmp)
        settings = {"cert_path": pki["leaf"], "key_path": pki["key"]}
        signed = self.invoke("document.sign.apply@1", settings)["outputs"]["document"]["path"]
        revised = os.path.join(self.tmp, "revised.pdf")
        with open(signed, "rb") as src, open(revised, "wb") as out:
            writer = IncrementalPdfFileWriter(src)
            writer.root["/PageLayout"] = generic.pdf_name("/TwoPageRight")
            writer.update_root()
            writer.write(out)

        output, report = self.verify(revised, {"trust_path": pki["ca"]})
        sig = report["signatures"][0]
        self.assertTrue(sig["intact"])
        self.assertFalse(sig["docmdp_ok"])
        for result in (sig, report, output["props"]):
            self.assertEqual(result["status"], "invalid")
            self.assertFalse(result["valid"])
            self.assertFalse(result["trusted"])
        self.assertTrue(sig["certificate_trusted"])

    def test_document_timestamp_is_not_a_second_signer(self):
        pki = _make_pki(self.tmp)
        settings = {"cert_path": pki["leaf"], "key_path": pki["key"]}
        signed = self.invoke("document.sign.apply@1", settings)["outputs"]["document"]["path"]
        signer = signers.SimpleSigner.load(key_file=pki["key"], cert_file=pki["leaf"])
        tsa = DummyTimeStamper(signer.signing_cert, signer.signing_key)
        stamped = os.path.join(self.tmp, "stamped.pdf")
        with open(signed, "rb") as src, open(stamped, "wb") as out:
            signers.PdfTimeStamper(tsa).timestamp_pdf(IncrementalPdfFileWriter(src), "sha256", output=out)

        output, report = self.verify(stamped, {"trust_path": pki["ca"]})
        self.assertEqual(report["signature_count"], 1)
        self.assertEqual(report["document_timestamp_count"], 1)
        self.assertEqual([s["field_name"] for s in report["signatures"]], ["Signature"])
        self.assertEqual(output["props"]["status"], "trusted")

    def test_offline_signing_rejects_a_required_remote_timestamp(self):
        form = os.path.join(self.tmp, "form.pdf")
        with open(SAMPLE, "rb") as src, open(form, "wb") as out:
            writer = IncrementalPdfFileWriter(src)
            seed = fields.SigSeedValueSpec(timestamp_server_url="https://tsa.invalid/", timestamp_required=True)
            fields.append_signature_field(writer, fields.SigFieldSpec("Signature", seed_value_dict=seed))
            writer.write(out)

        with patch.object(HTTPTimeStamper, "async_request_tsa_response", side_effect=AssertionError) as request:
            self.assert_error("document.sign.apply@1", {}, form, "sign.failed", "offline")
            self.invoke("document.sign.apply@1", {"field_name": "Other"}, form)
            request.assert_not_called()

    def test_certificate_bundle_and_encrypted_key(self):
        pki = _make_pki(self.tmp)
        output = self.invoke("document.sign.apply@1", {
            "cert_path": pki["bundle"], "key_path": pki["enc_key"], "key_password": "s3cret"})["outputs"]["document"]
        self.assertEqual(output["props"]["signer"], "Alice Signer")
        self.assertFalse(output["props"]["ephemeral_cert"])
        out, report = self.verify(output["path"], {"trust_path": pki["ca"]})
        self.assertEqual(report["status"], "trusted")
        self.assertTrue(out["props"]["trusted"])
        self.assertEqual(report["signatures"][0]["certificate_sha256"], pki["leaf_sha256"])
        self.assertEqual(len(report["signatures"][0]["trust_chain"]), 2)

    def test_reject_bad_credentials(self):
        pki = _make_pki(self.tmp)
        cases = [
            ({"cert_path": pki["leaf"]}, "provided together"),
            ({"key_path": pki["key"]}, "provided together"),
            ({"cert_path": pki["leaf"], "key_path": pki["enc_key"]}, "encrypted"),
            ({"cert_path": pki["leaf"], "key_path": pki["enc_key"], "key_password": "wrong"}, "decrypt"),
            ({"cert_path": pki["leaf"], "key_path": pki["key"], "key_password": "extra"}, "not encrypted"),
            ({"cert_path": pki["leaf"], "key_path": pki["other_key"]}, "does not match"),
            ({"cert_path": os.path.join(self.tmp, "missing.pem"), "key_path": pki["key"]}, "not found"),
        ]
        for settings, fragment in cases:
            with self.subTest(settings=settings):
                self.assert_error("document.sign.apply@1", settings, SAMPLE, "sign.credentials", fragment)

    def test_reject_bad_inputs_settings_and_trust(self):
        not_pdf = os.path.join(self.tmp, "note.txt")
        _write(not_pdf, b"hello")
        corrupt = os.path.join(self.tmp, "corrupt.pdf")
        _write(corrupt, b"%PDF-1.7\nthis is not really a pdf\n")
        cases = [
            ("document.sign.apply@1", {}, not_pdf, "input.not-pdf"),
            ("document.sign.verify@1", {}, not_pdf, "input.not-pdf"),
            ("document.sign.apply@1", {}, corrupt, "input.invalid-pdf"),
            ("document.sign.verify@1", {}, corrupt, "input.invalid-pdf"),
            ("document.sign.apply@1", {}, os.path.join(self.tmp, "missing.pdf"), "input.not-found"),
            ("document.sign.apply@1", {"digest": "md5"}, SAMPLE, "settings.invalid"),
            ("document.sign.verify@1", {"trust_path": os.path.join(self.tmp, "missing.pem")}, SAMPLE,
             "verify.trust"),
            ("document.sign.verify@1", {"trust_path": not_pdf}, SAMPLE, "verify.trust"),
        ]
        for cap, settings, document, code in cases:
            with self.subTest(cap=cap, code=code, document=os.path.basename(document)):
                self.assert_error(cap, settings, document, code)

    def test_resign_with_new_field_and_verify_both(self):
        first = self.invoke("document.sign.apply@1", {"signer_name": "Ada Lovelace"})["outputs"]["document"]
        self.assertEqual(first["props"]["signer"], "Ada Lovelace")
        once = first["path"]

        self.assert_error("document.sign.apply@1", {}, once, "sign.field-exists")

        second = self.invoke("document.sign.apply@1", {"field_name": "Approver", "reason": "Approve",
                                                       "location": "Paris"}, once)["outputs"]["document"]
        twice = second["path"]
        _, report = self.verify(twice)
        self.assertEqual(report["signature_count"], 2)
        self.assertTrue(report["valid"])
        self.assertTrue(report["intact"])
        self.assertEqual(report["status"], "untrusted")
        names = [sig["field_name"] for sig in report["signatures"]]
        self.assertEqual(names, ["Signature", "Approver"])
        first_sig, second_sig = report["signatures"]
        self.assertEqual(first_sig["signer_name"], "Ada Lovelace")
        self.assertEqual(first_sig["organization"], "CreativeWorkshop")
        self.assertTrue(first_sig["intact"])
        self.assertTrue(first_sig["valid"])
        self.assertEqual(first_sig["coverage"], "entire_revision")
        self.assertEqual(first_sig["modification_level"], "form_filling")
        self.assertIn("ACCEPTABLE_MODIFICATIONS", first_sig["summary"])
        self.assertTrue(second_sig["intact"])
        self.assertTrue(second_sig["valid"])
        self.assertEqual(second_sig["coverage"], "entire_file")
        self.assertEqual(second_sig["modification_level"], "none")
        self.assertEqual(second_sig["reason"], "Approve")
        self.assertEqual(second_sig["location"], "Paris")
        self.assertEqual(second_sig["summary"], "INTACT:UNTRUSTED,UNTOUCHED")

    def test_sign_encrypted_pdf(self):
        def encrypted(name, user_password):
            path = os.path.join(self.tmp, name)
            with open(SAMPLE, "rb") as src, open(path, "wb") as out:
                writer = copy_into_new_writer(PdfFileReader(src))
                writer.encrypt("owner-password", user_password)
                writer.write(out)
            return path

        response = self.invoke("document.sign.apply@1", document=encrypted("owner-only.pdf", ""))
        _, report = self.verify(response["outputs"]["document"]["path"])
        self.assertTrue(report["valid"], report)

        self.assert_error("document.sign.apply@1", {}, encrypted("user.pdf", "secret"), "input.encrypted")

    def test_verify_report_is_reproducible(self):
        signed = self.invoke("document.sign.apply@1", {"field_name": "Stable"})["outputs"]["document"]["path"]
        reports = []
        for document in (signed, signed, SAMPLE, SAMPLE):
            with open(self.invoke("document.sign.verify@1", document=document)["outputs"]["report"]["path"],
                      encoding="utf-8") as f:
                reports.append(f.read())
        self.assertEqual(reports[0], reports[1])
        self.assertEqual(reports[2], reports[3])

    def test_jsonrpc_protocol_and_error_mapping(self):
        out_dir = tempfile.mkdtemp(dir=self.tmp)
        requests = [
            "not json",
            json.dumps({"jsonrpc": "2.0", "id": 0, "method": []}),
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "nope"}),
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "invoke", "params": {
                "capability": "document.sign.nope@1", "inputs": {"document": {"path": SAMPLE}},
                "settings": {}, "output_dir": out_dir}}),
            json.dumps({"jsonrpc": "2.0", "id": 3, "method": "invoke", "params": {
                "capability": "document.sign.apply@1", "settings": {}, "output_dir": out_dir}}),
            json.dumps({"jsonrpc": "2.0", "id": 4, "method": "invoke", "params": {
                "capability": "document.sign.apply@1", "settings": {"digest": "md5"},
                "inputs": {"document": {"path": SAMPLE, "format": "pdf"}}, "output_dir": out_dir}}),
            json.dumps({"jsonrpc": "2.0", "id": 5, "method": "invoke", "params": {
                "capability": "document.sign.verify@1", "settings": {},
                "inputs": {"document": {"path": SAMPLE, "format": "pdf"}}, "output_dir": out_dir}}),
        ]
        env = {**os.environ, "PYTHONUTF8": "1"}
        proc = subprocess.run([sys.executable, "-I", "-X", "utf8", ADAPTER], input="\n".join(requests) + "\n",
                              capture_output=True, text=True, encoding="utf-8", env=env, timeout=180)
        responses = [json.loads(line) for line in proc.stdout.splitlines()]
        self.assertEqual([r["id"] for r in responses], [None, 0, 1, 2, 3, 4, 5])
        self.assertEqual([r["error"]["data"]["code"] for r in responses[:-1]], [
            "protocol.invalid-json", "protocol.unknown-method", "protocol.unknown-method",
            "provider.unsupported", "input.missing", "settings.invalid",
        ])
        for response in responses[:-1]:
            self.assertTrue(response["error"]["data"]["fix"])
        report_path = responses[-1]["result"]["outputs"]["report"]["path"]
        with open(report_path, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["status"], "unsigned")
        self.assertEqual(proc.stderr.strip(), "")


if __name__ == "__main__":
    unittest.main()
