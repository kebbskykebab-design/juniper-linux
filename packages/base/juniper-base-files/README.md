<!-- SPDX-License-Identifier: CC-BY-4.0 -->

# Juniper base-files

This source recipe builds a filesystem/configuration package using XBPS. Its public upstream reference is the [pinned Void base-files source](https://github.com/void-linux/void-packages/tree/1183ba140660ff38f736eddb31bc530c684f30fd/srcpkgs/base-files). The manifest defines installed paths and modes; Juniper-specific identity data is under `rootfs/`. Preserve the original upstream notice and separate license terms, as described in the root licensing index.

Some inherited upstream files are intentionally not redistributed in this source-only snapshot while individual rights and attribution are reviewed. The public staging manifest identifies exact upstream blobs and SHA-256 digests for a local disposable build checkout. Do not remove manifest entries, overwrite administrative files, or advertise the package as release-ready. The historical package license field does not establish rights for every inherited file; final package metadata and redistribution require review.

Do not execute the builder on a live installation. Test only in disposable workspaces using verified inputs; see the root source status and reproducibility guide. Historical version fields and package pins are not proof that a revised public source build reproduces an older image.
