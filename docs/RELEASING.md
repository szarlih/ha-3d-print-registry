# Release process

1. Make changes on a separate branch and open a pull request.
2. Review CI results and obtain maintainer approval before merging.
3. Bump the integration manifest version in the change being released.
4. After merge, open **Actions → Publish release → Run workflow**, select **main**, and start the workflow.
5. The workflow reruns CI and publishes the version from the manifest, with a `v` prefix. Existing releases are never overwritten.
6. Verify the release and installation manually.

The release contains an installation ZIP with the integration, dashboard JavaScript and examples. Extract it into the HA configuration directory according to the installation guide. HACS can install the integration directory, including bundled frontend modules, from the tagged release source. The optional ZIP remains available for manual installations. HACS validation is required before publication.

CI checks syntax and metadata, and runs the existing Python and JavaScript tests. It does not replace live Home Assistant testing. No secrets or personal access token are required; publication uses the repository's workflow token with contents write permission only in the publishing job.
