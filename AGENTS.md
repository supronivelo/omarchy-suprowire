# SuproWire for Omarchy

## Release checklist

For every release, check the Omarchy Marketplace separately from the
plugin repository and the SuproWire website.

1. Before tagging, compare the top-level `description` in `manifest.json`
   and the root `preview.png` with the current plugin. Correct outdated
   wording and recapture changed UI using fictional agents in an isolated
   Omarchy session. Review the README images, the SuproWire website
   screenshots and their localized descriptions at the same time.
2. After publishing, check the [catalog card](https://plugins.omarchy.org/)
   and [SuproWire detail page](https://plugins.omarchy.org/plugin.html?id=supronivelo.suprowire).
   Verify the version, description, thumbnail and full preview. Compare
   both images visually with `preview.png`. The catalog re-encodes them.
   In [catalog.json](https://plugins.omarchy.org/catalog.json), find
   `supronivelo.suprowire` and check `listingValidatedCommit` as well as
   `version`. The version can advance while an older preview remains live.
3. If the description or either preview is stale, check the source files
   on the public default branch and correct them if needed. Check for an
   existing update request. For a newer commit, use the marketplace's
   [update form](https://github.com/omacom/omarchy-plugin-marketplace/issues/new?template=verify-plugin.yml)
   and select **Verify and publish a newer upstream commit**. Use
   `supronivelo.suprowire`, `https://github.com/supronivelo/omarchy-suprowire`
   and the full current public HEAD from `git ls-remote origin HEAD`.
   Check that this SHA matches the intended release. If the branch moves
   during review, recheck the target before asking for approval.
   Follow the [update guide](https://github.com/omacom/omarchy-plugin-marketplace/blob/main/SUBMISSION.md#update-an-existing-listing).
4. Report the catalog URL and any pending request separately from the
   GitHub release. After approval, recheck the public description and
   both images before reporting the catalog update as complete.
