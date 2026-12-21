# install_ltx.sh download sources (P1-7)

## Priority (`LTX_SOURCE=auto`)

1. **ModelScope** (best CN reach; verified 2026-10-31 on XGC)
2. **hf-mirror.com**
3. **huggingface.co** (last; Xet CDN previously SSL EOF)

## Checksums

- LTX bytes: `6340744492`
- T5 bytes: `4893934904`
- LTX SHA256: `76aa8c4786af752fa6f951947129d5290c3c6c0b2fadcadea6b5e114ae2cad8f`

## Usage

```bash
bash install_ltx.sh --probe     # reachability only, no download
bash install_ltx.sh             # download/repair by priority
LTX_SOURCE=modelscope bash install_ltx.sh
```

LOCAL script delivery only — do not race P0-BA remote installs.
