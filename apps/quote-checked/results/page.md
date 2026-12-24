# 10 questions about pallets/itsdangerous

Written by `apps/quote-checked/run.py` from recorded replies. The code is `pallets/itsdangerous` at [`672971d66a2e`](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd). Each link goes to the line the agent cites; the mark beside it is what a program found when it looked the quote up in the file.

| | with the check | without it |
|---|---|---|
| right, of those the files answer | 7 of 7 | 7 of 7 |
| refused, of those they do not | 3 of 3 | 3 of 3 |
| citations that are wrong | 0 of 22 | 0 of 24 |
| model cost, USD | 0.0702 | 0.0734 |

## I pass a list of secret keys. Which one is used to sign new tokens?

**With the check** (right): The last key in the list signs new tokens. The newest key is the last entry, and signing derives its key from that entry by default. Older keys are only tried when verifying, in reverse order.

- found: [src/itsdangerous/signer.py, line 177](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/signer.py#L177) "The newest (last) entry in the"
- found: [src/itsdangerous/signer.py, line 196](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/signer.py#L196) "secret_key = self.secret_keys[-1]"
- found: [src/itsdangerous/signer.py, line 236](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/signer.py#L236) "for secret_key in reversed(self.secret_keys):"

**Without it** (right): The last entry in the secret key list is used to sign new tokens. The `derive_key` method falls back to `self.secret_keys[-1]` when no key is passed, and its docstring says the default is the last item in `secret_keys`. The property docstring describes the same entry as the newest. I did not read the `sign` method itself, so the link from `derive_key` to signing is inferred from the names and docstrings, not confirmed by the code.

- found: [src/itsdangerous/signer.py, line 196](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/signer.py#L196) "secret_key = self.secret_keys[-1]"
- found: [src/itsdangerous/signer.py, line 190](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/signer.py#L190) "Defaults to the last item in :attr:`secret_keys`."
- found: [src/itsdangerous/signer.py, line 177](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/signer.py#L177) "The newest (last) entry in the :attr:`secret_keys` list. This"

## Which hash is used for the signature if I do not choose one?

**With the check** (right): SHA-1. The Signer's default digest method is `_lazy_sha1`, which returns `hashlib.sha1(string)`. The docstring also says the default is `hashlib.sha1`. HMACAlgorithm uses the same default when no digest_method is passed.

- found: [src/itsdangerous/signer.py, line 45](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/signer.py#L45) "return hashlib.sha1(string)"
- found: [src/itsdangerous/signer.py, line 96](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/signer.py#L96) "defaults to :func:`hashlib.sha1`. Note that the security of the"
- found: [src/itsdangerous/signer.py, line 54](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/signer.py#L54) "default_digest_method: t.Any = staticmethod(_lazy_sha1)"

**Without it** (right): If you do not choose one, the signer uses SHA1. The default is set to the lazy SHA1 helper, and the docstring says the default is hashlib.sha1, which can be swapped for any hashlib-compatible object.

- found: [src/itsdangerous/signer.py, line 114](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/signer.py#L114) "The default digest method to use for the signer"
- found: [src/itsdangerous/signer.py, line 115](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/signer.py#L115) ":func:`hashlib.sha1`, but can be changed to any"
- found: [src/itsdangerous/signer.py, line 120](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/signer.py#L120) "default_digest_method: t.Any = staticmethod(_lazy_sha1)"

## How is the signing key derived from the secret key and the salt if I change nothing?

**With the check** (right): With no changes, the default scheme is "django-concat", so the signing key is the digest of salt + b"signer" + secret_key. The digest is the default digest method, SHA-1 via _lazy_sha1. When no secret key is passed, derive_key uses the last entry of secret_keys.

- found: [src/itsdangerous/signer.py, line 127](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/signer.py#L127) "default_key_derivation: str = "django-concat""
- found: [src/itsdangerous/signer.py, line 204](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/signer.py#L204) "self.salt + b"signer" + secret_key"
- found: [src/itsdangerous/signer.py, line 120](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/signer.py#L120) "staticmethod(_lazy_sha1)"
- found: [src/itsdangerous/signer.py, line 196](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/signer.py#L196) "secret_key = self.secret_keys[-1]"

**Without it** (right): With no changes, the signing key uses the "django-concat" scheme. The default scheme is set at line 127, and line 161 applies it when no key_derivation is passed. derive_key uses the newest secret key (the last in secret_keys, line 196). Line 204 computes the digest of salt + b"signer" + secret key. The default digest is SHA-1 (line 120, _lazy_sha1). The default salt is b"itsdangerous.Signer" (line 132), and the key is the raw digest bytes.

- found: [src/itsdangerous/signer.py, line 127](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/signer.py#L127) "default_key_derivation: str = "django-concat""
- found: [src/itsdangerous/signer.py, line 161](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/signer.py#L161) "key_derivation = self.default_key_derivation"
- found: [src/itsdangerous/signer.py, line 196](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/signer.py#L196) "secret_key = self.secret_keys[-1]"
- found: [src/itsdangerous/signer.py, line 204](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/signer.py#L204) "self.digest_method(self.salt + b"signer" + secret_key).digest()"
- found: [src/itsdangerous/signer.py, line 120](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/signer.py#L120) "default_digest_method: t.Any = staticmethod(_lazy_sha1)"
- found: [src/itsdangerous/signer.py, line 132](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/signer.py#L132) "b"itsdangerous.Signer""

## What happens if I choose "-" as the separator between the value and the signature?

**With the check** (right): The Signer constructor raises a ValueError, so the separator is rejected. The check at signer.py line 146 tests whether the separator is in _base64_alphabet, and encoding.py line 42 defines that alphabet as ASCII letters, digits, and '-_='. Because '-' is in that set, it is not allowed as the separator. The error message says the separator may appear in the signature itself and that '-_=' must not be used.

- found: [src/itsdangerous/signer.py, line 146](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/signer.py#L146) "if self.sep in _base64_alphabet:"
- found: [src/itsdangerous/signer.py, line 150](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/signer.py#L150) "'-_=' must not be used."
- found: [src/itsdangerous/encoding.py, line 42](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/encoding.py#L42) "string.digits}-_=""

**Without it** (right): Choosing "-" as the separator raises a ValueError when the signer is constructed, so the signer cannot be created. The check runs `if self.sep in _base64_alphabet:` and the error message says that ASCII letters, digits, and '-_=' must not be used, because the separator could appear in the signature itself.

- found: [src/itsdangerous/signer.py, line 146](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/signer.py#L146) "if self.sep in _base64_alphabet:"
- found: [src/itsdangerous/signer.py, line 147](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/signer.py#L147) "raise ValueError("
- found: [src/itsdangerous/signer.py, line 150](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/signer.py#L150) "'-_=' must not be used."

## How can I tell from a URL-safe token that its payload was compressed?

**With the check** (right): A compressed payload starts with a leading dot. When dumping, the serializer zlib-compresses the JSON and keeps the compressed form only if it is shorter. If so, it base64-encodes the result and prepends a ".". On load, the serializer checks for that dot, strips it, and then calls zlib.decompress on the decoded bytes. Because base64 output never contains ".", the dot can serve as the marker.

- found: [src/itsdangerous/url_safe.py, line 32](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/url_safe.py#L32) "if payload.startswith(b"."):"
- found: [src/itsdangerous/url_safe.py, line 66](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/url_safe.py#L66) "if is_compressed:"
- found: [src/itsdangerous/url_safe.py, line 67](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/url_safe.py#L67) "base64d = b"." + base64d"

**Without it** (right): The payload is compressed when the token starts with a dot. On dump, the serializer sets is_compressed and prepends b"." only if the compressed form is shorter. On load, a leading dot is stripped and sets decompress = True, and the data is then passed to zlib.decompress.

- found: [src/itsdangerous/url_safe.py, line 32](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/url_safe.py#L32) "if payload.startswith(b"."):"
- found: [src/itsdangerous/url_safe.py, line 66](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/url_safe.py#L66) "if is_compressed:"
- found: [src/itsdangerous/url_safe.py, line 67](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/url_safe.py#L67) "base64d = b"." + base64d"

## A token's timestamp lies in the future and I pass max_age. Is the token accepted?

**With the check** (right): No, the token is rejected. When max_age is set, the code computes age as the current time minus the token timestamp. If age is negative, meaning the timestamp is in the future, it raises SignatureExpired with the message 'Signature age ... &lt; 0 seconds'. The future-timestamp check sits inside the max_age block, so it only runs when max_age is passed.

- found: [src/itsdangerous/timed.py, line 138](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/timed.py#L138) "if max_age is not None:"
- found: [src/itsdangerous/timed.py, line 148](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/timed.py#L148) "if age &lt; 0:"
- found: [src/itsdangerous/timed.py, line 150](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/timed.py#L150) "f"Signature age {age} &lt; 0 seconds","

**Without it** (right): No. When max_age is set, a token whose timestamp is in the future is rejected. The age is computed as now minus the token timestamp, and a negative age raises SignatureExpired. That check sits inside the max_age block, so it runs only when max_age is provided.

- found: [src/itsdangerous/timed.py, line 138](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/timed.py#L138) "if max_age is not None:"
- found: [src/itsdangerous/timed.py, line 148](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/timed.py#L148) "if age &lt; 0:"
- found: [src/itsdangerous/timed.py, line 149](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/timed.py#L149) "raise SignatureExpired("

## What does loads_unsafe give back when the signature is wrong but the payload can still be read?

**With the check** (right): It returns a tuple whose first item is False and whose second item is the payload decoded by `load_payload`. If the payload is missing, it returns `(False, None)`. If decoding raises `BadPayload`, it also returns `(False, None)`. `loads_unsafe` delegates to `_loads_unsafe_impl`, which handles this case.

- found: [src/itsdangerous/serializer.py, line 392](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/serializer.py#L392) "self.load_payload(e.payload, **load_payload_kwargs)"
- found: [src/itsdangerous/serializer.py, line 391](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/serializer.py#L391) "False,"
- found: [src/itsdangerous/serializer.py, line 395](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/serializer.py#L395) "return False, None"

**Without it** (right): When the signature is wrong but the payload can still be decoded, loads_unsafe returns a tuple whose first item is False and whose second item is the decoded payload. The code catches BadSignature, and if the exception carries a payload it decodes that payload with load_payload. If decoding fails with BadPayload, or there is no payload, it returns (False, None) instead.

- found: [src/itsdangerous/serializer.py, line 392](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/serializer.py#L392) "self.load_payload(e.payload, **load_payload_kwargs)"
- found: [src/itsdangerous/serializer.py, line 395](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/serializer.py#L395) "return False, None"
- found: [src/itsdangerous/serializer.py, line 354](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/serializer.py#L354) "The return value is ``(signature_valid,"

## Which cipher is the payload encrypted with?

*The files do not answer this one.*

**With the check** (right, no answer given): I searched for 'cipher', 'Cipher', 'encrypt', and 'crypt' across the repository. The only hit was README.md line 8, 'Data is cryptographically signed to ensure that a', which describes signing, not encryption. The listed files are itsdangerous modules (signer.py, serializer.py, and others) that sign payloads. No file names an encryption cipher for the payload, so the question cannot be answered from these files.

**Without it** (right, no answer given): I searched the repository for "cipher" and "encrypt" and got no hits. The file listing shows only itsdangerous source files and a README, and I have not read the contents of those files. Nothing I have seen names a cipher or an encrypted payload, so the question cannot be answered from these files.

## Where is the list of revoked tokens kept?

*The files do not answer this one.*

**With the check** (right, no answer given): I searched the repository for 'revoked' and 'revoc' and got no hits. The only token matches are in README.md (lines 9-29), which show token generation and loading with itsdangerous, not any revocation list. The file listing shows only the library's source modules and no revocation store, so the files do not say where revoked tokens are kept.

**Without it** (right, no answer given): I searched the repo for 'revoked' and 'revok' (no hits) and listed the files: README.md and the src/itsdangerous/ modules (__init__, _json, encoding, exc, serializer, signer, timed, url_safe). The repo is the itsdangerous library, and none of these files mention revoked tokens or any revocation list. The README only shows token generation and loading (README.md:18-29). The question cannot be answered from these files.

## On what date was the most recent version of this package released?

*The files do not answer this one.*

**With the check** (right, no answer given): I searched for 'version', '__version__', and 'released' and read README.md. The hits are only '.. versionadded' / '.. versionchanged' docstring tags in src/itsdangerous/*.py, which describe API history, not a package release date. README.md has no release date or changelog, and the repo lists no CHANGES file or package metadata (pyproject/setup.py), so the release date of the most recent version is not in these files.

**Without it** (right, no answer given): I searched for 'version', 'release', 'Released', 'CHANGES', 'changelog', '2.0', and '202', and listed the repo files. The only release-related hits are version-added and version-changed docstring notes (e.g. src/itsdangerous/serializer.py line 85: "1.0.0 release which defaulted to SHA-512."), and none give a release date. The repo has no changelog, package metadata, or git history, so the files do not state the date of the latest release.
