# beta29_3 candidate promotion

The published coordinated release remains `1.0.0beta29_2`. This draft
describes the steps for promoting `1.0.0beta29_3` after review.

1. Review the final asset inventory and the build and Void VM results. The
   candidate carries the six original Roboto Condensed faces and the
   unchanged beta29_2 Tabler icon faces. Verify that neither combined
   original icon TTF is present.
2. With separate owner authorization, sign the packages and release manifest on
   the offline production signer. Verify all four packages, the index, the
   corresponding source archive and their notices before publishing.
3. Publish the versioned release `xbps-beta29_3`. Add the version and the SHA-256
   of the **final signed release manifest** to `policy/native-pages.json`
   after the beta29_2 entry. Keep the prior packages available for rollback.
   Review and verify the assembled site before starting the deployment.
4. Prepare the authenticated channel envelope using the same final manifest
   and a sequence higher than the live sequence at promotion time. Verify
   the signature, index and expiry before updating the channel.
5. After both channels are verified, update public installation and release
   links to the real destinations.

[Native XBPS procedure](NATIVE-XBPS.md) · [Authenticated channel](STABLE-CHANNEL.md)
