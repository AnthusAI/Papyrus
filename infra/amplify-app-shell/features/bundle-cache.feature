Feature: The Amplify build reuses the Python dependencies it already installed
  A site's backend has thirty-odd Python functions, and every Amplify build installed the pinned Papyrus wheel and its dependencies into
  each one from scratch, which took about three and a half minutes of every build. The functions share most of what they install, and
  what a build installs depends only on the pinned Papyrus version, so the generated production build spec names a directory for the
  finished installs and has Amplify keep it between builds. A new Papyrus version installs afresh and removes the older installs.
  A build with nothing kept installs exactly what it did before. Behaviour of the bundler: scripts/test-python-bundle-cache.ts.
  Executable by scripts/test-infra-bundle-cache.ts.

  Scenario: The backend build keeps its bundled Python dependencies between builds
    Given the generated production build spec of a site
    Then the backend phase sets the bundle cache directory before "npx papyrus-infra backend-deploy"
    And the frontend cache paths include that directory beside the npm and Next.js caches

  Scenario: The cache directory is hidden from the site's own tooling
    Given the directory the build spec names
    Then its name starts with a dot, so the TypeScript and Next.js file searches skip it

  Scenario: The staging build, which bundles nothing, is unchanged
    Given the generated staging build spec of a site
    Then it names no bundle cache directory
