"""pyhanko provider: speaks provider-protocol@1 for PDF digital signing and signature validation."""
import datetime
import json
import logging
import os
import sys
import tempfile
import warnings

warnings.filterwarnings("ignore")
for _logger in ("pyhanko", "pyhanko_certvalidator"):
    logging.getLogger(_logger).setLevel(logging.CRITICAL)

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from pyhanko.keys.pemder import load_certs_from_pemder
from pyhanko.pdf_utils.crypt import AuthStatus
from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
from pyhanko.pdf_utils.misc import PdfReadError
from pyhanko.pdf_utils.reader import PdfFileReader
from pyhanko.sign import fields, signers
from pyhanko.sign.general import SigningError
from pyhanko.sign.signers.pdf_signer import PdfSignatureMetadata
from pyhanko.sign.validation import ValidationContext, validate_pdf_signature

PROVIDER = "pyhanko"
UPSTREAM_VERSION = "0.38.2"
DEFAULT_SIGNER_NAME = "CreativeWorkshop Local Signer"
DEFAULT_FIELD_NAME = "Signature"


class ProviderError(Exception):
    """An expected failure with a stable code and a hint for the user."""

    def __init__(self, message, code="provider.failed", fix=""):
        super().__init__(message)
        self.code = code
        self.fix = fix


def _discard(path):
    try:
        if os.path.exists(path):
            os.remove(path)
    except OSError:
        pass


def _require_pdf(path):
    if not os.path.isfile(path):
        raise ProviderError(f"input file not found: {path}", code="input.not-found", fix="check the input path")
    with open(path, "rb") as f:
        head = f.read(1024)
    if b"%PDF-" not in head:
        raise ProviderError(f"input is not a PDF file: {os.path.basename(path)}", code="input.not-pdf",
                            fix="pass a PDF document")


# --------------------------------------------------------------------------- signing


def _ephemeral_signer(tmpdir, common_name):
    """Generate a throwaway root CA and signer certificate so signing works without credentials."""
    now = datetime.datetime.now(datetime.timezone.utc)
    organization = "CreativeWorkshop"

    root_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    root_name = x509.Name([
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, organization),
        x509.NameAttribute(NameOID.COMMON_NAME, "CreativeWorkshop Local Root CA"),
    ])
    root_ski = x509.SubjectKeyIdentifier.from_public_key(root_key.public_key())
    root_cert = (
        x509.CertificateBuilder()
        .subject_name(root_name)
        .issuer_name(root_name)
        .public_key(root_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(days=365))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(root_ski, critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_subject_key_identifier(root_ski), critical=False)
        .add_extension(x509.KeyUsage(
            digital_signature=False, content_commitment=False, key_encipherment=False,
            data_encipherment=False, key_agreement=False, key_cert_sign=True, crl_sign=True,
            encipher_only=False, decipher_only=False), critical=True)
        .sign(root_key, hashes.SHA256())
    )

    leaf_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    leaf_name = x509.Name([
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, organization),
        x509.NameAttribute(NameOID.COMMON_NAME, common_name),
    ])
    leaf_ski = x509.SubjectKeyIdentifier.from_public_key(leaf_key.public_key())
    leaf_cert = (
        x509.CertificateBuilder()
        .subject_name(leaf_name)
        .issuer_name(root_name)
        .public_key(leaf_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(days=365))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(leaf_ski, critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_subject_key_identifier(root_ski), critical=False)
        .add_extension(x509.KeyUsage(
            digital_signature=True, content_commitment=True, key_encipherment=False,
            data_encipherment=False, key_agreement=False, key_cert_sign=False, crl_sign=False,
            encipher_only=False, decipher_only=False), critical=True)
        .sign(root_key, hashes.SHA256())
    )

    root_path = os.path.join(tmpdir, "root-ca.pem")
    cert_path = os.path.join(tmpdir, "signer-cert.pem")
    key_path = os.path.join(tmpdir, "signer-key.pem")
    with open(root_path, "wb") as f:
        f.write(root_cert.public_bytes(serialization.Encoding.PEM))
    with open(cert_path, "wb") as f:
        f.write(leaf_cert.public_bytes(serialization.Encoding.PEM))
    with open(key_path, "wb") as f:
        f.write(leaf_key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                       serialization.NoEncryption()))
    signer = signers.SimpleSigner.load(key_file=key_path, cert_file=cert_path, ca_chain_files=[root_path])
    if signer is None:
        raise ProviderError("could not create a temporary signing certificate", code="sign.failed",
                            fix="provide cert_path and key_path explicitly")
    return signer


def _file_signer(tmpdir, cert_path, key_path, key_password):
    """Load the user's certificate (or chain) and private key, with clear errors for each failure."""
    for label, path in (("certificate", cert_path), ("private key", key_path)):
        if not os.path.isfile(path):
            raise ProviderError(f"{label} file not found: {path}", code="sign.credentials",
                                fix="check cert_path and key_path")
    try:
        chain = list(load_certs_from_pemder([cert_path]))
    except Exception as exc:
        raise ProviderError(f"could not read a certificate from {cert_path}: {exc}", code="sign.credentials",
                            fix="provide a PEM certificate whose first block is the signer certificate")
    if not chain:
        raise ProviderError(f"no certificate found in {cert_path}", code="sign.credentials",
                            fix="provide a PEM certificate whose first block is the signer certificate")

    password = key_password.encode("utf-8") if key_password else None
    try:
        with open(key_path, "rb") as f:
            key_bytes = f.read()
    except OSError as exc:
        raise ProviderError(f"could not read the private key {key_path}: {exc}", code="sign.credentials",
                            fix="check that key_path is a readable file")
    try:
        if b"-----BEGIN" in key_bytes:
            private_key = serialization.load_pem_private_key(key_bytes, password=password)
        else:
            private_key = serialization.load_der_private_key(key_bytes, password=password)
    except TypeError:
        if password is not None:
            raise ProviderError("the private key is not encrypted, but key_password was provided",
                                code="sign.credentials", fix="leave key_password empty for unencrypted keys")
        raise ProviderError("the private key is encrypted: set key_password", code="sign.credentials",
                            fix="pass the key password as key_password")
    except ValueError:
        if password is not None:
            raise ProviderError("could not decrypt the private key: check key_password", code="sign.credentials",
                                fix="check key_password")
        raise ProviderError("could not read the private key from key_path", code="sign.credentials",
                            fix="provide an unencrypted PEM or DER private key")
    except Exception as exc:
        raise ProviderError(f"could not load the private key: {exc}", code="sign.credentials",
                            fix="provide a PEM or DER private key")

    signer_cert = x509.load_der_x509_certificate(chain[0].dump())
    spki = serialization.PublicFormat.SubjectPublicKeyInfo
    key_public = private_key.public_key().public_bytes(serialization.Encoding.DER, spki)
    cert_public = signer_cert.public_key().public_bytes(serialization.Encoding.DER, spki)
    if key_public != cert_public:
        raise ProviderError("the private key does not match the certificate", code="sign.credentials",
                            fix="use the private key belonging to the first certificate in cert_path")

    # The library wants the signer certificate on its own; additional certificates in the
    # bundle are passed as the chain. A single-certificate file is handed over untouched.
    cert_file, chain_files = cert_path, None
    if len(chain) > 1:
        cert_file = os.path.join(tmpdir, "signer-cert.pem")
        with open(cert_file, "wb") as f:
            f.write(signer_cert.public_bytes(serialization.Encoding.PEM))
        chain_files = [cert_path]
    signer = signers.SimpleSigner.load(key_file=key_path, cert_file=cert_file, ca_chain_files=chain_files,
                                       key_passphrase=password)
    if signer is None:
        raise ProviderError("could not load the signing key and certificate", code="sign.credentials",
                            fix="check cert_path, key_path, and key_password")
    names = signer_cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)
    label = names[0].value if names else signer_cert.subject.rfc4514_string()
    return signer, label


def _sign_document(src, s, out_dir):
    _require_pdf(src)
    field_name = str(s.get("field_name") or "").strip() or DEFAULT_FIELD_NAME
    reason = str(s.get("reason") or "").strip()
    location = str(s.get("location") or "").strip()
    signer_name = str(s.get("signer_name") or "").strip() or DEFAULT_SIGNER_NAME
    cert_path = str(s.get("cert_path") or "").strip()
    key_path = str(s.get("key_path") or "").strip()
    key_password = str(s.get("key_password") or "")
    digest = str(s.get("digest") or "sha256").strip().lower()
    if digest not in ("sha256", "sha384", "sha512"):
        raise ProviderError(f"unsupported digest {digest!r}", code="settings.invalid",
                            fix="use sha256, sha384, or sha512")
    ephemeral = not cert_path and not key_path
    if not ephemeral and not (cert_path and key_path):
        raise ProviderError("cert_path and key_path must be provided together", code="sign.credentials",
                            fix="set both cert_path and key_path, or leave both empty to use a temporary signer")

    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, "signed.pdf")
    with tempfile.TemporaryDirectory(prefix="cw-pyhanko-") as tmp:
        if ephemeral:
            try:
                signer, signer_label = _ephemeral_signer(tmp, signer_name), signer_name
            except ProviderError:
                raise
            except (ValueError, TypeError) as exc:
                raise ProviderError(f"could not create a temporary signing certificate: {exc}",
                                    code="sign.credentials",
                                    fix="use a shorter or simpler signer_name, or provide cert_path and key_path")
        else:
            signer, signer_label = _file_signer(tmp, cert_path, key_path, key_password)

        metadata = PdfSignatureMetadata(field_name=field_name, md_algorithm=digest,
                                        reason=reason or None, location=location or None)
        try:
            with open(src, "rb") as inf, open(out, "wb") as outf:
                writer = IncrementalPdfFileWriter(inf)
                # owner-password-only PDFs open with an empty password
                if writer.prev.encrypted and writer.encrypt("").status == AuthStatus.FAILED:
                    raise ProviderError("pyhanko could not open this encrypted PDF without a password",
                                        code="input.encrypted",
                                        fix="remove the encryption with document.pdf.decrypt, then sign")
                for _, _, ref in fields.enumerate_sig_fields(writer, filled_status=False, with_name=field_name):
                    seed = ref.get_object().get("/SV")
                    if seed is not None and fields.SigSeedValueSpec.from_pdf_object(seed).timestamp_required:
                        raise SigningError("this field requires a timestamp, which is unavailable offline")
                signers.sign_pdf(writer, metadata, signer, output=outf)
        except ProviderError:
            _discard(out)
            raise
        except SigningError as exc:
            _discard(out)
            if "appears to be filled already" in str(exc):
                raise ProviderError(f"signature field {field_name!r} already exists in this PDF",
                                    code="sign.field-exists",
                                    fix="choose another field_name to add a further signature")
            raise ProviderError(f"could not sign PDF: {exc}", code="sign.failed",
                                fix="check the input PDF and the signing settings")
        except PdfReadError as exc:
            _discard(out)
            raise ProviderError(f"could not read PDF: {exc}", code="input.invalid-pdf",
                                fix="check that the document is a complete PDF")
        except Exception as exc:
            _discard(out)
            raise ProviderError(f"could not sign PDF: {exc}", code="sign.failed",
                                fix="check the input PDF and the signing settings")

    props = {"bytes": os.path.getsize(out), "field_name": field_name, "signer": signer_label,
             "digest_algorithm": digest, "ephemeral_cert": ephemeral}
    return {"outputs": {"document": {"path": out, "format": "pdf", "props": props}}}


# --------------------------------------------------------------------------- verification


def _load_trust(trust_path):
    if not os.path.isfile(trust_path):
        raise ProviderError(f"trust certificate file not found: {trust_path}", code="verify.trust",
                            fix="check trust_path, or leave it empty to verify integrity without trust")
    try:
        roots = list(load_certs_from_pemder([trust_path]))
    except Exception as exc:
        raise ProviderError(f"could not read trusted certificates from {trust_path}: {exc}", code="verify.trust",
                            fix="provide a PEM file containing one or more root certificates")
    if not roots:
        raise ProviderError(f"no certificates found in {trust_path}", code="verify.trust",
                            fix="provide a PEM file containing one or more root certificates")
    return roots


def _enum_name(value):
    if value is None:
        return ""
    return getattr(value, "name", str(value)).lower()


def _signature_field(sig, key):
    try:
        value = sig.sig_object.get(key)
    except Exception:
        return ""
    return "" if value is None else str(value)


def _first_text(value):
    if isinstance(value, (list, tuple)):
        value = value[0] if value else ""
    return str(value) if value else ""


def _describe_signer(sig):
    info = {"signer_name": "", "organization": "", "subject": "", "issuer": "",
            "serial_number": "", "certificate_sha256": ""}
    try:
        cert = sig.signer_cert
        subject = cert.subject.native
        info["organization"] = _first_text(subject.get("organization_name"))
        info["signer_name"] = (_first_text(subject.get("common_name")) or info["organization"]
                               or cert.subject.human_friendly)
        info["subject"] = cert.subject.human_friendly
        info["issuer"] = cert.issuer.human_friendly
        info["serial_number"] = format(cert.serial_number, "X")
        info["certificate_sha256"] = cert.sha256.hex()
    except Exception:
        pass
    return info


def _signature_status(valid, trusted, revoked):
    if revoked:
        return "revoked"
    if not valid:
        return "invalid"
    return "trusted" if trusted else "untrusted"


def _inspect_signature(sig, context):
    try:
        field_name = sig.field_name or ""
    except Exception:
        field_name = ""
    entry = {
        "field_name": field_name,
        "signer_name": "", "organization": "", "subject": "", "issuer": "",
        "serial_number": "", "certificate_sha256": "",
        "signing_time": "", "digest_algorithm": "", "signature_mechanism": "",
        "reason": _signature_field(sig, "/Reason"), "location": _signature_field(sig, "/Location"),
        "intact": False, "valid": False, "trusted": False, "certificate_trusted": False, "revoked": False,
        "coverage": "", "modification_level": "", "docmdp_ok": False,
        "trust_problem": "", "trust_chain": [], "summary": "INVALID", "status": "invalid",
    }
    entry.update(_describe_signer(sig))
    try:
        entry["digest_algorithm"] = sig.md_algorithm or ""
    except Exception:
        pass
    try:
        status = validate_pdf_signature(sig, signer_validation_context=context, ts_validation_context=context)
    except Exception as exc:
        entry["error"] = f"{type(exc).__name__}: {exc}"
        return entry

    intact = bool(status.intact)
    valid = bool(intact and status.valid and status.docmdp_ok and status.seed_value_ok)
    trusted = bool(valid and status.bottom_line)
    revoked = bool(status.revoked)
    entry.update({
        "intact": intact, "valid": valid, "trusted": trusted, "revoked": revoked,
        "certificate_trusted": bool(status.trusted),
        "docmdp_ok": bool(status.docmdp_ok),
        "digest_algorithm": status.md_algorithm or entry["digest_algorithm"],
        "signature_mechanism": status.pkcs7_signature_mechanism or "",
        "coverage": _enum_name(status.coverage),
        "modification_level": _enum_name(status.modification_level),
        "trust_problem": _enum_name(status.trust_problem_indic),
        "summary": status.summary(),
        "status": _signature_status(valid, trusted, revoked),
    })
    if status.signer_reported_dt is not None:
        entry["signing_time"] = status.signer_reported_dt.isoformat()
    if status.validation_path:
        entry["trust_chain"] = [cert.subject.human_friendly for cert in status.validation_path]
    return entry


def _verify_document(src, s, out_dir):
    _require_pdf(src)
    os.makedirs(out_dir, exist_ok=True)
    trust_path = str(s.get("trust_path") or "").strip()
    roots = _load_trust(trust_path) if trust_path else []
    context = ValidationContext(trust_roots=roots, allow_fetching=False, revocation_mode="soft-fail")
    try:
        with open(src, "rb") as f:
            reader = PdfFileReader(f)
            if reader.encrypted:
                reader.decrypt("")
            signatures = [_inspect_signature(sig, context) for sig in reader.embedded_regular_signatures]
            timestamp_count = len(reader.embedded_timestamp_signatures)
    except ProviderError:
        raise
    except Exception as exc:
        raise ProviderError(f"could not read PDF: {exc}", code="input.invalid-pdf",
                            fix="check that the document is a complete, unencrypted PDF")

    count = len(signatures)
    intact = count > 0 and all(entry["intact"] for entry in signatures)
    valid = count > 0 and all(entry["valid"] for entry in signatures)
    trusted = count > 0 and all(entry["trusted"] for entry in signatures)
    revoked = any(entry["revoked"] for entry in signatures)
    if count == 0:
        status, summary = "unsigned", "unsigned"
    else:
        status = _signature_status(valid, trusted, revoked)
        summary = f"signed, intact, {status}" if status in ("trusted", "untrusted") else f"signed, {status}"

    report = {
        "signed": count > 0,
        "signature_count": count,
        "document_timestamp_count": timestamp_count,
        "valid": valid,
        "intact": intact,
        "trusted": trusted,
        "trust_anchors": len(roots),
        "status": status,
        "summary": summary,
        "signatures": signatures,
    }
    out = os.path.join(out_dir, "report.json")
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
        f.write("\n")
    props = {"signed": report["signed"], "signature_count": count, "valid": valid,
             "trusted": trusted, "status": status}
    return {"outputs": {"report": {"path": out, "format": "json", "props": props}}}


# --------------------------------------------------------------------------- protocol


HANDLERS = {
    "document.sign.apply": _sign_document,
    "document.sign.verify": _verify_document,
}


def invoke(params):
    cap = str(params.get("capability") or "").split("@")[0]
    handler = HANDLERS.get(cap)
    if handler is None:
        raise LookupError(cap)
    document = (params.get("inputs") or {}).get("document") or {}
    src = document.get("path")
    if not src:
        raise ProviderError("missing input document path", code="input.missing",
                            fix="pass a PDF through the document input port")
    out_dir = params.get("output_dir")
    if not out_dir:
        raise ProviderError("missing output_dir", code="output.missing", fix="send an output_dir in the request")
    return handler(src, params.get("settings") or {}, out_dir)


def describe(_params):
    return {"provider": PROVIDER, "upstream_version": UPSTREAM_VERSION,
            "bindings": [f"{name}@1" for name in HANDLERS]}


METHODS = {"describe": describe, "invoke": invoke}


def _error(request_id, code, message, fix):
    return {"jsonrpc": "2.0", "id": request_id,
            "error": {"code": -32000, "message": message,
                      "data": {"code": code, "message": message, "fix": fix}}}


def main():
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            req = json.loads(line)
            if not isinstance(req, dict):
                raise ValueError("request must be a JSON object")
        except ValueError as exc:
            resp = _error(None, "protocol.invalid-json", f"invalid JSON request: {exc}",
                          "send one JSON object per line")
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
            continue
        rid = req.get("id")
        name = req.get("method")
        method = METHODS.get(name) if isinstance(name, str) else None
        try:
            if method is None:
                resp = _error(rid, "protocol.unknown-method", f"unknown method {name!r}",
                              "use describe or invoke")
            else:
                resp = {"jsonrpc": "2.0", "id": rid, "result": method(req.get("params") or {})}
        except LookupError as exc:
            resp = _error(rid, "provider.unsupported", f"pyhanko does not implement {exc}",
                          "check machine.yaml bindings")
        except ProviderError as exc:
            resp = _error(rid, exc.code, str(exc), exc.fix)
        except Exception as exc:
            resp = _error(rid, "provider.failed", f"{type(exc).__name__}: {exc}",
                          "check that the input is a valid PDF")
        sys.stdout.write(json.dumps(resp) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
