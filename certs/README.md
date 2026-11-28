# OpenK HTTPS certificate chain

The OpenK gateway currently sends only the leaf certificate for
`*.ingcare.com`. It does not send the intermediate certificates, while the
Python `requests` client cannot download them automatically through the
certificate AIA extension.

These official Let's Encrypt certificates complete the chain:

- `lets-encrypt-yr1.der`: `CN=YR1,O=Let's Encrypt,C=US`
  - Source: `http://yr1.i.lencr.org/`
  - SHA-256: `13949634D99CD6FD6AA80BC034FEFACCEB1969FEEF986586713ECDBB05758D3F`
- `isrg-root-yr.der`: `CN=Root YR,O=ISRG,C=US`
  - Source: `http://yr.i.lencr.org/`
  - SHA-256: `072639D0B140D5BFFAE16AD9C3F6CC6086040621F51EE61A6D46A8915C07CF76`

`Root YR` is cross-signed by `ISRG Root X1`, which is already included in
`certifi`. At runtime the application appends these certificates to the
`certifi` bundle and retains normal hostname and certificate-chain validation.
