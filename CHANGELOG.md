# Changelog

## [1.17.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v1.16.3...v1.17.0) (2026-12-21)


### Features

* accept dispatched /nvskills-ci requests in the NVSkills request workflow ([#681](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/681)) ([0585b9a](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/0585b9a3463545db70cadb0a9657dd1ea6970a5e))
* add a client action for the shared Fern docs publisher ([#683](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/683)) ([30217dc](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/30217dcbdce2bea88e205ab918cbc2b3d397b4c1))
* ask the CI-Events broker for CODEOWNERS roster answers ([#667](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/667)) ([6c566be](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/6c566beb85bf6597c6f8653f5136e9eae3eade3f))
* ask the release writer to push generated files and run release-please ([#676](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/676)) ([97009cd](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/97009cd84af9221bd5981f26ed85e86b188a469d))
* **code-freeze:** announce /cherrypick instead of cherry-pick labels ([#633](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/633)) ([fb3b45e](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/fb3b45eed8585aafae60297464a004eb209fc95a))
* **code-freeze:** request release freezes from CI-Events ([#663](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/663)) ([047b0f9](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/047b0f983460f54757402f8b92af6d54c59cead1))
* expand CODEOWNERS teams through an OIDC exchange ([#660](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/660)) ([03b8dbf](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/03b8dbf75a54aa539e1af6c1ca8c565540a02b7b))
* **guardwords:** support a read-only catalog deploy key ([#640](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/640)) ([7c09a9e](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/7c09a9e67a5cd4f2e73803114195d6705738d6c1))
* let notify-ci-failure tag a Slack user group ([#669](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/669)) ([7cc74f6](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/7cc74f6c85eb6b11e9632a4a2a0d6af972aabcba))
* let notify-ci-failure tag several Slack user groups ([#670](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/670)) ([4c0274a](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/4c0274a4cbeadc6a8b58bc071c8cda6647756529))
* **preflight:** use the CI-Events broker for SSO and NVSkills requests ([#664](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/664)) ([8f1d0be](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/8f1d0be4ca56756c0e8990fe0adce8e32bb5dba8))
* publish discussions and push by blob reference through the release writer ([#677](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/677)) ([5cb9f96](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/5cb9f9695fd9fdf0b94f1f814d71e07d5fb653b8))
* **release:** ask the release writer for version bumps and GitHub releases ([#673](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/673)) ([ef5bdc5](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/ef5bdc50a769fa69c86be05782f8c03233268d38))
* **reviewers:** protect app signing in default-branch workflows ([#647](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/647)) ([cddd364](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/cddd364c6a6254682f252f53fc8f7e15769bdfe0))
* **reviewers:** verify explicit mirror handoff before selecting a writer ([#651](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/651)) ([8bc6c61](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/8bc6c61aee47c4f5642b43a392514f2a8e35c44a))
* **review:** mirror GitHub CODEOWNERS onto GitLab native CODEOWNERS ([#653](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/653)) ([d6ad888](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/d6ad888fa420a414f9f929950e622796428b67ef))
* **review:** reuse github review pools for gitlab merge requests ([#627](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/627)) ([6433b3b](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/6433b3b14022abe1a72da8baac638944b36e3099))
* **triage:** reconcile community labels with repository job tokens ([#642](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/642)) ([0472fc3](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/0472fc397f9d6de36d928cae2aa270d91eb2c71d))
* **workflows:** preserve caller policies across shared workflow updates ([#650](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/650)) ([19667c9](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/19667c9a387fc1517862bf4970514299f1abfd9d))
* **workflows:** support protected release apps and scoped team lookups ([#636](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/636)) ([55cc544](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/55cc5446f6f10455191f78eb2c8f53bc9028aa97))


### Bug Fixes

* **ci:** declare protected reviewer keys and isolate guardwords inputs ([#648](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/648)) ([cc596ca](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/cc596cae8de0c457ebd5a7aeb5d764c549f56ffd))
* drop the NVIDIA_MANAGEMENT_ORG_PAT fallback from the CODEOWNERS check ([#672](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/672)) ([e042428](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/e0424282d22c74be0fc33c2d909c03ddba70109d))
* **freeze:** isolate release writes from the selected source ([#656](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/656)) ([7b51484](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/7b51484156c3d589d362e4c3719706dcd01a0783))
* map the NVIDIA CI CODEOWNERS service account ([#662](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/662)) ([fbebe46](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/fbebe46e4954212a82897a290e5beb3992dc83d8))
* **review:** assign reviewers to unassigned gitlab merge requests ([#631](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/631)) ([f6e8ed5](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/f6e8ed5837b263566534bf0dff0d83a7c653ca8b))
* **reviewers:** restore workflow links in team failure alerts ([#652](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/652)) ([7cd1700](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/7cd170039b236e6a92d5cfe8307c077f8c81c84a))
* **reviewers:** restrict pull request lookup to read access ([#654](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/654)) ([cac9f0e](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/cac9f0e66fbc558b010c470f1d5eddff2fc8d349))
* **reviewers:** scope team review tokens to the caller repository ([#643](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/643)) ([39d60a4](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/39d60a41dbd0f21c065492160394cd4c29ec86ce))
* **review:** let the pr-review rubric approve clean reviews ([#658](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/658)) ([d07b36d](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/d07b36d85b8ef54bc35b385cad2467cf64d9e807))
* **review:** stop assigning gitlab reviewers from review pools ([#637](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/637)) ([8a895fc](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/8a895fc3b1e1d23866c273937e36b229cfd76729))
* **template:** pin code freeze to the /cherrypick PSA ([#634](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/634)) ([f9af1d0](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/f9af1d0a1c995ac62b289d8f2a9733a3d15b6b77))
* **template:** pin code freeze to the release writer merge commit ([#665](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/665)) ([0fe199f](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/0fe199f1ae7a6f8ae4b5c2eafebfc30a89a4d68e))
* **triage:** classify community authors from the SSO roster ([#644](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/644)) ([f47f58b](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/f47f58bcf571d7dee8678e0fc5f6eec7800dadd4))
* **triage:** remove checkout from the legacy community bot ([#646](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/646)) ([60ab30e](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/60ab30e64eef6e68648a3c6c31c7521ac686420b))
* **triage:** verify the owner of enrolled label repositories ([#645](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/645)) ([6a00c96](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/6a00c96e7eabe93c731177dab7e649861074825e))
* **workflows:** pass dynamic values to shell commands as data ([#638](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/638)) ([b6b4df4](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/b6b4df4160277e1048091f972eda0c51319bc845))
* **workflows:** read approval queue state with the job token ([#639](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/639)) ([682ca61](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/682ca61a1885d50dad6a9dbefb05377f1d5c5c61))

## [1.16.3](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v1.16.2...v1.16.3) (2026-11-16)


### Bug Fixes

* AUT-2973 trust nemo automation bot for internal CI runners ([#624](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/624)) ([81939a8](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/81939a8a2aaf83f7366e8e407e75cbf82b9819dd))

## [1.16.2](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v1.16.1...v1.16.2) (2026-11-12)


### Bug Fixes

* preserve release notes across file transport failures ([#620](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/620)) ([1ea8987](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/1ea89871720f31b9cacfd40655ad5151edd8be6f))

## [1.16.1](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v1.16.0...v1.16.1) (2026-11-06)


### Bug Fixes

* diff suggested-reviewer changed files against the PR merge-base ([#616](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/616)) ([5568008](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/556800827f7d58d3ecf5a2a6d76477947fe0f15e))

## [1.16.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v1.15.1...v1.16.0) (2026-11-06)


### Features

* add Autobot review configuration ([#613](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/613)) ([1a6de61](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/1a6de61788b18256d5dbb6a62ecc5e450ae51983))
* add shared grouped Python Renovate presets ([#604](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/604)) ([c28ec96](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/c28ec9648579c60ee7f77b397d911feb22c39f37))


### Bug Fixes

* **suggest-reviewers:** read CODEOWNERS from the default branch ([#615](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/615)) ([848a6f2](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/848a6f2ec3ee5cef76a373136cde098e6293a467))

## [1.15.1](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v1.15.0...v1.15.1) (2026-10-14)


### Bug Fixes

* keep the guardwords catalog clone out of the committing index ([#605](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/605)) ([44fb48a](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/44fb48a001ae2aa3eb63801406b18f0d142c6f01))

## [1.15.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v1.14.0...v1.15.0) (2026-10-12)


### Features

* scan PR descriptions in the guardwords workflow ([#602](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/602)) ([3453d89](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/3453d898b59a43d4dadbfb168dff81fc7ce88074))

## [1.14.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v1.13.0...v1.14.0) (2026-10-09)


### Features

* add reusable guardwords check workflow ([#599](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/599)) ([a5aaf7d](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/a5aaf7d8b074d6b04d06f75566a57eda2fd7e173))

## [1.13.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v1.12.2...v1.13.0) (2026-10-08)


### Features

* add shared CI failure Slack summary action ([#593](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/593)) ([631c404](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/631c404d00a9e60afc591cd071d35d2e18f82fc6))
* **code-freeze:** add github app authentication ([#592](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/592)) ([61445a1](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/61445a177938967f70c94094b98402e979452151))
* ping PR author and merger on cherry-pick failure alert ([#597](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/597)) ([ae97cb2](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/ae97cb2b59c62c194d71a7c95111acc85715808b))

## [1.12.2](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v1.12.1...v1.12.2) (2026-10-02)


### Bug Fixes

* open the cherry-pick PR as PAT, not the App token ([#589](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/589)) ([773c653](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/773c65328c4ade3106483cafed7fbbf78e9816ae))

## [1.12.1](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v1.12.0...v1.12.1) (2026-10-01)


### Bug Fixes

* use PAT, not the App token, for the /ok to test comment ([#587](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/587)) ([5d6b32f](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/5d6b32f25afe29f62549ec8238b88c24ee8ff6aa))

## [1.12.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v1.11.0...v1.12.0) (2026-09-30)


### Features

* support single-target cherry-pick direction and CI label carryover ([#584](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/584)) ([486cfe7](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/486cfe7f4ce409ec3b6c06f46beead444fb20c3b))

## [1.11.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v1.10.1...v1.11.0) (2026-09-23)


### Features

* add build wheel environment input ([#566](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/566)) ([4ba12f7](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/4ba12f712f03d20c9fe60ddb959117ceec7fdd74))


### Bug Fixes

* refresh SSO release assets before retrying downloads ([#582](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/582)) ([dd2a544](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/dd2a5444b3d2870911e73430714626eed2316351))

## [1.10.1](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v1.10.0...v1.10.1) (2026-09-16)


### Bug Fixes

* read changed-files matches from disk, not a giant env var ([#573](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/573)) ([28c72f8](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/28c72f837e145313e789b4e8dbc18fc66f049d4c))

## [1.10.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v1.9.2...v1.10.0) (2026-09-15)


### Features

* Python port of _suggest_reviewers.yml (no JS/actions-github-script) ([#570](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/570)) ([3f26101](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/3f2610125e0dd3c2dbde78598911b285ae421e0c))
* Python port of the CODEOWNERS org-membership check ([#571](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/571)) ([c323d18](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/c323d1895284bf5d9ba68c95bd5f531b68e12822))

## [1.9.2](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v1.9.1...v1.9.2) (2026-09-06)


### Bug Fixes

* expose attempt-independent runner label base ([#567](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/567)) ([2f35537](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/2f3553721a14d3ba6b48d72383b7c39224c6539a))

## [1.9.1](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v1.9.0...v1.9.1) (2026-08-27)


### Bug Fixes

* AUT-2166 tighten Claude review authorization ([#561](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/561)) ([6f6f506](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/6f6f50631fadf4a3f7b813926e80322fb82bfccc))
* fail Slack alerts on HTTP rejection ([#563](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/563)) ([5bc7a03](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/5bc7a0327f326f97eed97b17f1458f2a3376b848))

## [1.9.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v1.8.10...v1.9.0) (2026-08-26)


### Features

* add ephemeral runner routing workflow ([#560](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/560)) ([4a2b02c](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/4a2b02ca23c9b42d9f87c9597e90685cd70b6117))


### Bug Fixes

* avoid duplicate community follow-up labels ([#548](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/548)) ([f1fdd63](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/f1fdd634b464dd3aebb6c7dec9beead24f19183f))

## [1.8.10](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v1.8.9...v1.8.10) (2026-08-13)


### Bug Fixes

* abort when SSO list download fails ([#547](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/547)) ([87d7dd1](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/87d7dd1b638a0c47058a195e0e60ee79df1afa6b))
* resolve cherry-pick pull requests from merge commits ([#544](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/544)) ([6e5017e](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/6e5017e435b6904acfef8ae38c90c9a431505d3b))

## [1.8.9](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v1.8.8...v1.8.9) (2026-08-07)


### Bug Fixes

* **community:** route app tokens by installation ([#541](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/541)) ([eebe2d3](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/eebe2d394f9f5c0857d009767e471191e8954fe2))

## [1.8.8](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v1.8.7...v1.8.8) (2026-08-06)


### Bug Fixes

* preserve community bot membership checks ([#538](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/538)) ([559a1f9](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/559a1f9f1918be82363afb2cbc8ee824e19acf6f))

## [1.8.7](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v1.8.6...v1.8.7) (2026-08-03)


### Bug Fixes

* trust svcnemo-autobot in community labeling ([#535](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/535)) ([df8dcb4](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/df8dcb48d0749dabb5eae5ff45d36d7f0bf571b8))

## [1.8.6](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v1.8.5...v1.8.6) (2026-08-02)


### Bug Fixes

* trust svcnemo-autobot in SSO check ([#533](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/533)) ([e58e3b6](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/e58e3b6631161a5de373d4acc45523a8b647be5d))

## [1.8.5](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v1.8.4...v1.8.5) (2026-07-29)


### Bug Fixes

* tolerate trailing whitespace in /claude review trigger phrase ([#531](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/531)) ([220aeab](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/220aeab0838301875d9182fe9aa408c9eed9f2a5))

## [1.8.4](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v1.8.3...v1.8.4) (2026-07-15)


### Bug Fixes

* Claude review comment identity and publish contract ([#525](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/525)) ([e630cd2](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/e630cd279a71a988c168aa7d8be1bb0c34290f3b))

## [1.8.3](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v1.8.2...v1.8.3) (2026-07-10)


### Bug Fixes

* allow Claude review top-level PR comments ([#523](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/523)) ([3ce78b3](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/3ce78b38564a6e2ac3443ef350cd4dc3b77fa5e8))

## [1.8.2](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v1.8.1...v1.8.2) (2026-07-10)


### Bug Fixes

* Fix claude review merge conflict ([#521](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/521)) ([e06f922](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/e06f922ac5241af765420f612cdea717c4982c4c))

## [1.8.1](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v1.8.0...v1.8.1) (2026-07-09)


### Bug Fixes

* harden automated code review ([#519](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/519)) ([4080220](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/40802207e5230f2a4632598c0a8100f953507224))

## [1.8.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v1.7.5...v1.8.0) (2026-07-09)


### Features

* AUT-760 pin GitHub Actions to immutable commit SHAs ([#513](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/513)) ([f567841](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/f56784116c79108e19370caa7f6bd9c5d52dd7dd))
* **docs:** Get Fern token from AWS Secrets Mgr ([#508](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/508)) ([63b9543](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/63b95437a95aad077ebb76c6a98bea86ae62af41))

## [1.7.5](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v1.7.4...v1.7.5) (2026-07-09)


### Bug Fixes

* handle local copyright base refs ([#516](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/516)) ([5cb7260](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/5cb7260d389ee8473778e0d91edb21476fcdaad9))

## [1.7.4](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v1.7.3...v1.7.4) (2026-07-08)


### Bug Fixes

* checkout reusable workflow source for copyright checker ([#514](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/514)) ([5510b97](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/5510b9763cfb111707fa6b378d5daf731f47325c))

## [1.7.3](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v1.7.2...v1.7.3) (2026-07-08)


### Bug Fixes

* use workflow ref for copyright checker ([#511](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/511)) ([350e7f6](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/350e7f6acecc59c1d52ffbac4057d1bf60226fa5))

## [1.7.2](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v1.7.1...v1.7.2) (2026-07-08)


### Bug Fixes

* accept SPDX copyright headers ([#510](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/510)) ([6be5b36](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/6be5b360f060d87f8e30aac11796229d504473eb))
* remove hardcoded uv 0.7.2 pin in build-wheel step ([#503](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/503)) ([961fcdf](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/961fcdf928e59c0fb71e001c15eb25ee2deb5a39))

## [1.6.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v1.5.1...v1.6.0) (2026-06-25)


### Features

* Use deployment: false for environments ([#498](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/498)) ([2d1e439](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/2d1e439bb124b6c49de612a6761131952ab33930))

## [1.5.1](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v1.5.0...v1.5.1) (2026-06-03)


### Bug Fixes

* Add GITHUB_TOKEN to all community bot steps ([#495](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/495)) ([0211d55](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/0211d5507fef149a83de50b2cf5723b595ee06b2))

## [1.5.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v1.4.3...v1.5.0) (2026-06-03)


### Features

* Use app token for community bot ([#493](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/493)) ([3ca4f19](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/3ca4f19b8e909b5b3e18f55b08d19f73d16a9b05))

## [1.4.3](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v1.4.2...v1.4.3) (2026-06-03)


### Bug Fixes

* catch direct URL dependencies in validate-wheel before publish ([#491](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/491)) ([5e3aa91](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/5e3aa912eab1f7273a4992ed6d5d52b3698bbb56))

## [1.4.2](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v1.4.1...v1.4.2) (2026-06-03)


### Bug Fixes

* make code-freeze next-version pre-release/dev tags configurable ([#487](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/487)) ([c6b8345](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/c6b8345c9f3b3930082bf54d92af6ebc134c017c))

## [1.4.1](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v1.4.0...v1.4.1) (2026-06-03)


### Bug Fixes

* bump peter-evans/create-pull-request from v6 to v8 ([#484](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/484)) ([c6e96e8](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/c6e96e892f476686d41c45f45935b6a88eaa9ad9))

## [1.4.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v1.3.0...v1.4.0) (2026-05-26)


### Features

* mirror release-branch protection onto fake-release/* ([#480](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/480)) ([01a3e3f](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/01a3e3f0c325fa357326f8f1905a52aac19d0ded))

## [1.2.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v1.1.0...v1.2.0) (2026-05-09)


### Features

* **release:** forward docs-no-extras through release-library ([#473](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/473)) ([0680019](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/06800198b6e79e8ac5de7fb0e77a7d25bf43f9b4))

## [1.1.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v1.0.0...v1.1.0) (2026-05-08)


### Features

* plumb docs-sync-all input through release workflows ([#471](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/471)) ([daa481e](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/daa481e8adb9f4745ebcfac4974e3816cff22818))

## [1.0.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.94.2...v1.0.0) (2026-05-07)


### ⚠ BREAKING CHANGES

* `_build_test_publish_wheel.yml` no longer accepts the `dry-run` input. Callers that passed `dry-run: true` should remove the line. Callers that need to skip publishing should use `no-publish: true`.

### Features

* Major refactoring of the release-workflows ([#466](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/466)) ([e93676c](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/e93676c37b259fef73e738242d817b9276fb619c))

## [0.94.2](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.94.1...v0.94.2) (2026-05-06)


### Bug Fixes

* Bump actions to address node 20 warning ([#468](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/468)) ([4bbdbe7](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/4bbdbe7f0b15f322172574cffb662da7dfe81d91))
* improve approved-unmerged PR detection and add GraphQL retry ([#467](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/467)) ([76ecd74](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/76ecd74a19ef9f292dfe10dc5efbb1b31247f83a))

## [0.94.1](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.94.0...v0.94.1) (2026-04-28)


### Bug Fixes

* bump _build_test_publish_wheel.yml to v0.88.1 in _release_library.yml ([#464](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/464)) ([e2db37d](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/e2db37d379822988147452aa2dc10d0ae491ff62))

## [0.94.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.93.0...v0.94.0) (2026-04-21)


### Features

* Replace needs-follow-up label with waiting-on-maintainers ([#460](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/460)) ([797c2ab](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/797c2abf7b3edfb35af573159b3e993870265eb7))
* Use LLM for identifying follow-up issues ([#457](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/457)) ([e1995c1](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/e1995c1b5afc1fc50140aefec426b531b5163c13))

## [0.93.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.92.0...v0.93.0) (2026-04-16)


### Features

* Bump workflow ([#455](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/455)) ([47578e0](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/47578e094bc078f151a368ae836320e89aa828bb))

## [0.92.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.91.0...v0.92.0) (2026-04-16)


### Features

* Add extra-no-build-isolation-packages input ([#453](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/453)) ([72d1163](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/72d1163d731f5a9f55939d8c2685a30c2d7018c1))

## [0.91.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.90.0...v0.91.0) (2026-04-15)


### Features

* add reusable _sync_skills workflow and CLAUDE.md ([#448](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/448)) ([eea9f2f](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/eea9f2fc8c88d2c3e0ea90b6e6d1cb1607595591))


### Bug Fixes

* Revert waiting-for-customer label ([#451](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/451)) ([4fdba94](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/4fdba94afc980f46181655723e52335f8479bad5))

## [0.90.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.89.0...v0.90.0) (2026-04-14)


### Features

* add waiting-for-customer label management ([#449](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/449)) ([fcdf2f7](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/fcdf2f79c8b95dded7c836c9ff56be84a68300b7))

## [0.89.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.88.1...v0.89.0) (2026-04-14)


### Features

* add waiting-for-customer label management to follow-up issues script ([#446](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/446)) ([ccdc488](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/ccdc488d77b567a57efd8982bfd5622923922521))

## [0.88.1](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.88.0...v0.88.1) (2026-04-09)


### Bug Fixes

* set NO_VCS_VERSION=1 in wheel build step ([#443](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/443)) ([881f284](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/881f284a83494776b71ff24a679fd9626785d5a8))

## [0.88.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.87.0...v0.88.0) (2026-04-03)


### Features

* add thumbs-up reaction to triggering comment in claude review workflow ([#431](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/431)) ([a7f9c31](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/a7f9c314cf705f7db8390730d129464430fe3909))

## [0.87.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.86.1...v0.87.0) (2026-04-01)


### Features

* add extra-no-build-isolation-packages input to wheel build workflow ([#440](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/440)) ([833caa8](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/833caa8c2a9ef69f01b2487a3c12c7c592f7b007))

## [0.86.1](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.86.0...v0.86.1) (2026-03-31)


### Bug Fixes

* Install `poetry-dynamic-versioning` ([#438](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/438)) ([ddfaa9a](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/ddfaa9a7ea4ceeded9919b964fae43f7dcd15ba6))

## [0.86.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.85.0...v0.86.0) (2026-03-31)


### Features

* auto-create cherry-pick label after release branch push ([#436](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/436)) ([2bd5c67](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/2bd5c67d4b6e9f72d5a0096e046c916ae14e82ac))

## [0.85.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.84.0...v0.85.0) (2026-03-31)


### Features

* add `release-branch-prefix` input to code freeze workflow ([#434](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/434)) ([511da59](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/511da5981eb502c4b4f9372b7ea08e6fe16ca61e))

## [0.84.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.83.0...v0.84.0) (2026-03-31)


### Features

* Dummy commit to trigger release ([#432](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/432)) ([7fdc76a](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/7fdc76a8a47cbdb71ea3d06e8be9e5bc8149d7be))

## [0.82.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.81.1...v0.82.0) (2026-03-25)


### Features

* Allow no-extras arg for building docs with uv ([#429](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/429)) ([46f49e2](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/46f49e27cf92073fa65ceb1dc2a3c743d5e44846))


### Bug Fixes

* re-apply needs-follow-up label when commits pushed after review feedback ([#409](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/409)) ([bbd132c](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/bbd132cb792acd95b694555ea03d5569b111af66))

## [0.81.1](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.81.0...v0.81.1) (2026-03-20)


### Bug Fixes

* Bump build workflow ([#424](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/424)) ([e02be30](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/e02be3088fb0428f0e0b39874a860415837d5ec4))

## [0.81.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.80.3...v0.81.0) (2026-03-20)


### Features

* add hatch support to release_library version bump step ([#422](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/422)) ([6422718](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/642271887bedaa5c613264564fa587981a740a37))

## [0.80.3](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.80.2...v0.80.3) (2026-03-20)


### Bug Fixes

* Increase max wait attempts ([#420](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/420)) ([87fd928](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/87fd928ed453b0e9ac9f980e795a43dddaecd8a1))

## [0.80.2](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.80.1...v0.80.2) (2026-03-20)


### Bug Fixes

* add retry with exponential backoff to sphinx linkcheck ([#417](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/417)) ([842ef1e](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/842ef1eecee8488a22ffc658e9e4f34072c59372))

## [0.80.1](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.80.0...v0.80.1) (2026-03-19)


### Bug Fixes

* sso_users_filename input type in preflight ([#415](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/415)) ([42aac07](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/42aac07759b9c2c367ae76760786ca9e6949dd2a))

## [0.80.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.79.1...v0.80.0) (2026-03-19)


### Features

* Allow passing sso_users_filename to preflight ([#413](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/413)) ([539aac2](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/539aac21f1105aa0840f7279c20b131a17af8271))

## [0.79.1](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.79.0...v0.79.1) (2026-03-17)


### Bug Fixes

* Set boostrap-sha ([#411](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/411)) ([3a95d55](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/3a95d55176bd0a0a2e5e1ad5e4432d3964091c2b))

## [0.79.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.78.1...v0.79.0) (2026-03-13)


### Features

* Add claude_review template ([#405](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/405)) ([f1fd34f](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/f1fd34fe81e14d3849e75c69f7a48cb0cd1603bc))

## [0.78.1](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.78.0...v0.78.1) (2026-03-06)


### Bug Fixes

* Exclude draft PRs from needing follow-up ([#403](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/403)) ([a33342b](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/a33342be3773097b62cca35013d2a9d8be1494ba))

## [0.78.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.77.1...v0.78.0) (2026-03-05)


### Features

* Allow custom registry in the build containers job ([#401](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/401)) ([0e905a8](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/0e905a882aa329b768807ae3ca35cd8e12a6e009))

## [0.77.1](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.77.0...v0.77.1) (2026-03-04)


### Bug Fixes

* Version mgmt for Hatch ([#399](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/399)) ([6d177cb](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/6d177cbd892f074094b2657664f625831e382db7))

## [0.77.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.76.2...v0.77.0) (2026-02-26)


### Features

* Expose container-options ([#396](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/396)) ([3f8a8e1](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/3f8a8e18c0059d9324facffc94f8370d4ad7398f))

## [0.76.2](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.76.1...v0.76.2) (2026-02-26)


### Bug Fixes

* Pass submodule to second build job ([#394](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/394)) ([4bd325a](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/4bd325a1254265bf6564cb72c66dc1c380201e81))

## [0.76.1](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.76.0...v0.76.1) (2026-02-26)


### Bug Fixes

* Docs release secrets ([#392](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/392)) ([d1c2786](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/d1c27867b842944998ff663454fd5303c7eaff85))

## [0.76.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.75.0...v0.76.0) (2026-02-26)


### Features

* Bump build-workflow II ([#390](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/390)) ([7e420af](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/7e420af702097f3ad55f02c668441350743846c1))

## [0.75.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.74.0...v0.75.0) (2026-02-25)


### Features

* Bump build-workflow ([#388](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/388)) ([5951130](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/5951130590ed016044fc5ff14c76acd475c5a479))

## [0.74.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.73.2...v0.74.0) (2026-02-23)


### Features

* Allow option to update or not update docs version picker ([#385](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/385)) ([2e45605](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/2e456054225b8989d0924e9ff86fbd98613c6428))

## [0.73.2](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.73.1...v0.73.2) (2026-02-19)


### Bug Fixes

* SSO for non-PR events ([#383](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/383)) ([d525868](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/d525868a00a234b3c09b01ccf449118cb8852845))

## [0.73.1](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.73.0...v0.73.1) (2026-02-19)


### Bug Fixes

* Exempt svcnvidia-nemo-ci ([#381](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/381)) ([a9ddd15](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/a9ddd1550a5325ca87f018a475097f3a249eb072))

## [0.73.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.72.0...v0.73.0) (2026-02-18)


### Features

* Allow docs and changelog to be published in a Github release ([#377](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/377)) ([e733dd8](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/e733dd8d70da4746260f66241ceeb20eba6b83d8))

## [0.72.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.71.0...v0.72.0) (2026-02-15)


### Features

* Minor change to docs publishing to force release ([#375](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/375)) ([492f819](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/492f819658534a83669bceb8fa67ccbbe98a5b09))

## [0.71.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.70.2...v0.71.0) (2026-02-06)


### Features

* Enable docs version override when releasing docs ([#366](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/366)) ([5a817b6](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/5a817b6355a6939383bd2dfedbd2b235c7664956))

## [0.70.2](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.70.1...v0.70.2) (2026-02-05)


### Bug Fixes

* Increase fetch-depth ([#370](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/370)) ([756a10c](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/756a10cc29a5d63f1672dd79594e8fe21259fbf3))

## [0.70.1](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.70.0...v0.70.1) (2026-02-04)


### Bug Fixes

* Make build-test-publish workflow compatible with MBridge ([#367](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/367)) ([a68897d](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/a68897d289c64569d344d54e5ffdd8c880be08c8))
* Make build-test-publish workflow compatible with MBridge ([#367](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/367)) ([a68897d](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/a68897d289c64569d344d54e5ffdd8c880be08c8))

## [0.70.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.69.1...v0.70.0) (2026-01-30)


### Features

* Update secrete detector with message to help resolve ([#363](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/363)) ([eb4dfde](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/eb4dfdeafb85ae599844e655904d92df91cf8548))


### Bug Fixes

* Remove needs-follow-up label from dev branch MCore PRs ([#364](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/364)) ([c2991ea](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/c2991ea92e5aff4a48d4da5b4e856044ad0009bf))

## [0.69.1](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.69.0...v0.69.1) (2026-01-15)


### Bug Fixes

* Update preflight to run CI workloads on main branch on default runners ([#360](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/360)) ([d4732f3](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/d4732f38f2ba5d052be3c0b32d32f9fcc978e9ec))

## [0.69.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.68.0...v0.69.0) (2026-01-12)


### Features

* Add job to identify follow-up community issues ([#356](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/356)) ([da1dd2a](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/da1dd2a3585de6e58590f42446a54cf1b9e2e8f8))
* Include PR requests as follow-up issues ([#358](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/358)) ([f8d9245](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/f8d924576125319623169e7f75cdd4ded0c60a95))


### Bug Fixes

* Allow nested projects for code-freeze ([#359](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/359)) ([137ea42](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/137ea42c802ccdfcb7f5238108a2f1faaacebdb2))

## [0.68.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.67.2...v0.68.0) (2026-01-06)


### Features

* Add sso check and runner select to cicd-preflight ([#352](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/352)) ([6f83306](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/6f83306729ca796cc84eb02f898c0c3a1d4c2e0d))

## [0.67.2](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.67.1...v0.67.2) (2026-01-06)


### Bug Fixes

* Fix logic for publishing to latest ([#353](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/353)) ([ecd1334](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/ecd133443a0e9dbccf56a68f6fcc7b72db83f406))

## [0.67.1](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.67.0...v0.67.1) (2025-12-19)


### Bug Fixes

* Specify test file name ([#350](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/350)) ([d9444c2](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/d9444c24ed141153599e3ededf9bdc1375e30bc2))

## [0.67.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.66.8...v0.67.0) (2025-12-18)


### Features

* Build docs for given commit ([#347](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/347)) ([5a8f61d](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/5a8f61d8f7b8c09f17bda22840d74dec2d5ae112))
* Publish to S3 and purge cache ([#345](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/345)) ([8c4947f](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/8c4947fe70d7b607b295e5d98fbbb8683f096c25))

## [0.66.8](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.66.7...v0.66.8) (2025-12-04)


### Bug Fixes

* Allow release workflow to clone submodules ([#342](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/342)) ([d2d4fd4](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/d2d4fd440f04b3bcd9e79986966f0a9353c71a11))

## [0.66.7](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.66.6...v0.66.7) (2025-12-02)


### Bug Fixes

* Allow checking multiple copyright lines ([#340](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/340)) ([0f18697](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/0f1869773432c1892278c499c3b268a4a6dbcd8f))

## [0.66.6](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.66.5...v0.66.6) (2025-11-27)


### Bug Fixes

* Dummy change to trigger 0.66.6 release ([#338](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/338)) ([31b989e](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/31b989e4a001d7a6623e35f83e465abc0ba1d2ca))

## [0.66.5](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.66.4...v0.66.5) (2025-11-25)


### Bug Fixes

* Bump release workflow ([#335](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/335)) ([b4a6850](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/b4a6850efbd9a28904f8590627ac150b554fd69a))

## [0.66.4](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.66.3...v0.66.4) (2025-11-25)


### Bug Fixes

* Default of build-test-publish wheel workflow ([#333](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/333)) ([5cb6722](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/5cb67225084fd527149e8bc897bf49722e379282))

## [0.66.3](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.66.2...v0.66.3) (2025-11-25)


### Bug Fixes

* Bump release workflow ([#331](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/331)) ([d316f05](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/d316f05b35d4b7d37e9185a159bf655049f6143a))

## [0.66.2](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.66.1...v0.66.2) (2025-11-25)


### Bug Fixes

* Remove default of build-test-publish wheel workflow ([#329](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/329)) ([1645c6a](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/1645c6ab2b5d7a62e6473771e2d78d8048890f0b))

## [0.66.1](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.66.0...v0.66.1) (2025-11-25)


### Bug Fixes

* update _build_publish_wheel ([#327](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/327)) ([6ade1e7](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/6ade1e7abc1ff832fe5af00e8475a0cd1035ebbc))

## [0.66.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.65.13...v0.66.0) (2025-11-20)


### Features

* enhance logs for debugging ([#325](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/325)) ([558306d](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/558306d63fa9c452702b6a617c5083fa27acd14b))

## [0.65.13](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.65.12...v0.65.13) (2025-11-03)


### Bug Fixes

* Run copyright-checker on merge-commit ([#323](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/323)) ([f90b5af](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/f90b5affbd3ea985354d404682568788b3ff9d05))

## [0.65.12](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.65.11...v0.65.12) (2025-10-28)


### Bug Fixes

* Use BASE_SHA instead of BASE_REF ([#321](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/321)) ([5aff951](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/5aff951f7b12e0d10fe539de094ef8af5e5df5f8))

## [0.65.11](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.65.10...v0.65.11) (2025-10-27)


### Bug Fixes

* Update copyright checker ([#319](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/319)) ([e821a54](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/e821a543eacabd0c5405c9e8d225ad5bf6da0729))

## [0.65.10](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.65.9...v0.65.10) (2025-10-25)


### Bug Fixes

* CI workflows are those on main/dev ([#317](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/317)) ([c6af072](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/c6af072120012c93ab43c8e0c3167f995d428580))

## [0.65.9](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.65.8...v0.65.9) (2025-10-24)


### Bug Fixes

* Bump version ([#316](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/316)) ([96c8dce](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/96c8dce0df54ed7f9f9ae4fe259f13ad01459f19))
* Remove arg ([#314](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/314)) ([064fc06](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/064fc0636f390e5bac6993fe52b2b271ed738785))

## [0.65.8](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.65.7...v0.65.8) (2025-10-24)


### Bug Fixes

* Remove input ([#312](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/312)) ([f793f5f](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/f793f5ff99d491dc079df48af85d94825a34f050))

## [0.65.7](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.65.6...v0.65.7) (2025-10-24)


### Bug Fixes

* Bump workflow ([#310](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/310)) ([abbc97a](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/abbc97a3ee2db680ca36d5699af2ebcad6c6dc2a))

## [0.65.6](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.65.5...v0.65.6) (2025-10-24)


### Bug Fixes

* Print date in helper message ([#308](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/308)) ([df09ae2](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/df09ae2dc63c40718c4a1d709ece15c734873e8a))

## [0.65.5](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.65.4...v0.65.5) (2025-10-23)


### Bug Fixes

* Emit merge_queue event ([#306](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/306)) ([c672c6b](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/c672c6b43e1c39bcb57734765b2536a99ccfded9))

## [0.65.4](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.65.3...v0.65.4) (2025-10-23)


### Bug Fixes

* Copyright checker ([#304](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/304)) ([9f6a754](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/9f6a7543bbda0fec8af0ec11d6171a2b7254cca7))

## [0.65.3](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.65.2...v0.65.3) (2025-10-23)


### Bug Fixes

* copyright checker 2 ([#302](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/302)) ([d2928fc](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/d2928fc0c6cc0f40ff142b39cb30d35adf462130))

## [0.65.2](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.65.1...v0.65.2) (2025-10-23)


### Bug Fixes

* copyright checker ([#300](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/300)) ([5f8dd6b](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/5f8dd6b92538673bdda2091bd9a4054c9787b336))

## [0.65.1](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.65.0...v0.65.1) (2025-10-13)


### Bug Fixes

* Upgrade setuptools  ([#298](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/298)) ([e76fe4b](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/e76fe4b0757a87091b9a88baf646bbbfc68c46c7))

## [0.65.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.64.2...v0.65.0) (2025-10-10)


### Features

* Emit `is_merge_group` ([#295](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/295)) ([0e8c006](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/0e8c0065789c299692fbbea62471554927dcd9e9))

## [0.64.2](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.64.1...v0.64.2) (2025-10-02)


### Bug Fixes

* Pre-flight for on main ([#284](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/284)) ([eb46ad5](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/eb46ad5b00cdb512644abaa6b84415a80a5ce93b))

## [0.64.1](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.64.0...v0.64.1) (2025-10-01)


### Bug Fixes

* Don't check for label on branches ([#282](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/282)) ([1c6d028](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/1c6d02820b6e05df13d3938ae7023c111bc86437))

## [0.64.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.63.2...v0.64.0) (2025-10-01)


### Features

* Skip on label `docs-only` ([#279](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/279)) ([c2328da](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/c2328da717aa00c066b37cd21a7f281443fe7d2d))

## [0.63.2](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.63.1...v0.63.2) (2025-10-01)


### Bug Fixes

* Check-imports ([#278](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/278)) ([951bf47](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/951bf47940f9210d66c9c4e56e166c4a95167558))

## [0.63.1](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.63.0...v0.63.1) (2025-09-30)


### Bug Fixes

* Small fixes at the build-test-push wheel ([#276](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/276)) ([85b9f88](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/85b9f88d2756113423994b0ec606c2fdfb0725ae))

## [0.63.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.62.1...v0.63.0) (2025-09-25)


### Features

* Run CI for cherry-pick if repo uses NVKS runner ([#251](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/251)) ([6b64b76](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/6b64b76359ccea8e228a7f3b232ebed9a2d95d1e))


### Bug Fixes

* Fix secret detector to work with forks ([#272](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/272)) ([8b096f3](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/8b096f35c8aa5b7781951dcbe1e6936850370fa3))

## [0.62.1](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.62.0...v0.62.1) (2025-09-24)


### Bug Fixes

* **ci:** avoid potential racing conditions  ([#270](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/270)) ([53a8026](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/53a8026fe3f52335933430925fc56650ea7ea42d))

## [0.62.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.61.1...v0.62.0) (2025-09-21)


### Features

* Update build_docs to release it ([#268](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/268)) ([24c871c](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/24c871c6dbb123f507224f14e808a21c155c6ae1))

## [0.61.1](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.61.0...v0.61.1) (2025-09-18)


### Bug Fixes

* **ci/notify:** fixes the github url in notifications ([#265](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/265)) ([55746af](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/55746afc9498b4d96753f2140f7010c3bca8bcc7))

## [0.61.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.60.0...v0.61.0) (2025-09-16)


### Features

* **release:** tag with the pyproject-name ([#263](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/263)) ([ff1abd8](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/ff1abd8181c98f8ea77c9a42bac85933cc0ea126))

## [0.60.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.59.0...v0.60.0) (2025-09-15)


### Features

* wheel -&gt; unique ([#261](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/261)) ([abb5a2e](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/abb5a2e5a09e74e8cc96496acedf506d0232744e))

## [0.59.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.58.0...v0.59.0) (2025-09-03)


### Features

* Trigger release ([#257](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/257)) ([7b660e0](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/7b660e078f7af9ebe58d1618085de49959b81ffb))

## [0.58.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.57.0...v0.58.0) (2025-09-03)


### Features

* Allow build-test-publish wheel to operate in a subdir ([#253](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/253)) ([43ab940](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/43ab940b52801b12ebcc53565d1efb619dd5c6eb))

## [0.57.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.56.0...v0.57.0) (2025-09-03)


### Features

* Update docs broken links check for docs directory and requirements ([#252](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/252)) ([87141b6](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/87141b6993fa434432e54ab557243e2832e451c7))

## [0.56.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.55.0...v0.56.0) (2025-09-03)


### Features

* Add linkcheck to build docs workflow ([#249](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/249)) ([a015f31](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/a015f316f2cb17dce2bb1907fc85efdfaec972f8))

## [0.55.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.54.4...v0.55.0) (2025-08-27)


### Features

* Enable build test publish wheel to checkout submodules ([#247](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/247)) ([27ffefb](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/27ffefbbbf1c5f6b3a0a5be2b4369942122c5a7c))

## [0.54.4](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.54.3...v0.54.4) (2025-08-26)


### Bug Fixes

* Check for org membership ([#245](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/245)) ([da13522](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/da13522858dc4b12f6040d577045cdbb3aa64838))

## [0.54.3](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.54.2...v0.54.3) (2025-08-16)


### Bug Fixes

* Jobs only on success or not failure ([#242](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/242)) ([406802c](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/406802c2382bde637884911f2144575baec88a5c))

## [0.54.2](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.54.1...v0.54.2) (2025-08-16)


### Bug Fixes

* Consider repos with src directory ([#239](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/239)) ([11e345d](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/11e345df6a8e1ebd0467a3f1ea9280d60c855ac4))

## [0.54.1](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.54.0...v0.54.1) (2025-08-15)


### Bug Fixes

* Improvements to the auto-release-bot ([#237](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/237)) ([8deb967](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/8deb9671b1d2f78b78db31c2d39768d2ed37ab53))

## [0.54.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.53.0...v0.54.0) (2025-08-14)


### Features

* Auto push version bump to target branch ([#236](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/236)) ([e6035a2](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/e6035a25ce9ef87cc939db1a7b916ce7b7e28adf))
* Extend community bot to add community issues to a given project id ([#232](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/232)) ([65fdc80](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/65fdc80184c1b8693d7365a6e94311691b1dac26))

## [0.53.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.52.0...v0.53.0) (2025-08-13)


### Features

* Detect deployment workflow ([#233](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/233)) ([f969984](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/f969984576df0b7d65089bd290c5872961b64496))

## [0.52.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.51.0...v0.52.0) (2025-07-31)


### Features

* Add build-contexts to _build_container ([#230](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/230)) ([23c5581](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/23c5581eac396bc1b8be18145f11a12928227ca0))

## [0.51.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.50.0...v0.51.0) (2025-07-30)


### Features

* add_secrets_detector ([#216](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/216)) ([47a0955](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/47a095595b53b1ebcf54fde023b0419a65a4a571))


### Bug Fixes

* Bump build-test-publish for release ([#229](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/229)) ([459d019](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/459d0196806eb477a318a9be99ed112ec697f5d1))

## [0.50.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.49.1...v0.50.0) (2025-07-28)


### Features

* Support alpha version release ([#225](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/225)) ([908cc9c](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/908cc9c9d4cf3ebe368282bc4edbab68f2fe448a))

## [0.49.1](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.49.0...v0.49.1) (2025-07-25)


### Bug Fixes

* Run community bot in protected environment ([#223](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/223)) ([02ebe49](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/02ebe49b01e22dcc8eab59933db6058da536617c))

## [0.49.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.48.0...v0.49.0) (2025-07-23)


### Features

* Add new arguments to release workflow ([#220](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/220)) ([25f78a7](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/25f78a7edf14b278fe1ddb12a2b1b6d6b2b96f36))

## [0.48.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.47.0...v0.48.0) (2025-07-23)


### Features

* Support custom image and runner as well as no-build-isolation ([#218](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/218)) ([8ecf429](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/8ecf42994bd4d5d46aff33951ccffbb3647ccbaf))
* Upload built docs to Github artifact ([#217](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/217)) ([6d01de7](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/6d01de7454d8c9e80f501083275bfef470775445))

## [0.47.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.46.0...v0.47.0) (2025-07-17)


### Features

* Update release workflow ([#214](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/214)) ([4e6b07c](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/4e6b07c4394e86ee5917868de2d7421afc45f657))

## [0.46.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.45.0...v0.46.0) (2025-07-17)


### Features

* Allow src dir ([#212](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/212)) ([3afec9f](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/3afec9fb617666eda9ee326d89774815ea4a8de5))

## [0.45.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.44.0...v0.45.0) (2025-07-16)


### Features

* CICD pre-flight ([#210](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/210)) ([c6e5896](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/c6e589695a12bcb4462ec63f1bbdafa7c73709a7))

## [0.44.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.43.0...v0.44.0) (2025-07-09)


### Features

* Add exempt label ([#207](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/207)) ([47ea0ca](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/47ea0cab6449f809dff1a860a80129d34b80004f))
* Auto-discover collaborators ([#206](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/206)) ([484c4aa](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/484c4aa817b8aed7d8dfb52140aacfaf6d2f19df))

## [0.43.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.42.0...v0.43.0) (2025-07-08)


### Features

* community issue bot ([#199](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/199)) ([dc9b20b](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/dc9b20b4b189ef6f4d71c9004d1e22e4a6c5fca6))


### Bug Fixes

* Checkout repo ([#204](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/204)) ([d405873](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/d405873205433b9f5c6fc6bbd3046ca211feaab4))
* Input maintainers ([#205](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/205)) ([891e90b](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/891e90baf2eb3f8341eeb8e0137aacdf620222cc))

## [0.42.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.41.0...v0.42.0) (2025-06-30)


### Features

* Add build-docs template to repo-template ([#197](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/197)) ([2f2ad2a](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/2f2ad2a5b92f75b30480dec3c3c931dd3282ceb5))

## [0.41.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.40.1...v0.41.0) (2025-06-30)


### Features

* Build docs workflow ([#194](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/194)) ([943d2df](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/943d2df3798dbd60d7fbcd4f8c6f9bfead4a0835))

## [0.40.1](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.40.0...v0.40.1) (2025-06-30)


### Bug Fixes

* Fix template ([#191](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/191)) ([dbdf174](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/dbdf17479e2d8537f0ffb869e7369be754d70d61))

## [0.40.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.39.0...v0.40.0) (2025-06-25)


### Features

* Bump tomlfile ([#190](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/190)) ([006c4b9](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/006c4b94c70f3b28fdedc97dd8298d2655d32ecb))


### Bug Fixes

* Fix template ([#186](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/186)) ([50197f3](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/50197f3d9bb4d6bd07115aa2c3b197c7c20f4a2e))

## [0.39.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.38.0...v0.39.0) (2025-06-24)


### Features

* `Check imports` action ([#187](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/187)) ([52b400b](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/52b400b13306c3f5614dac4da8d51d43b1d90e8c))

## [0.38.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.37.0...v0.38.0) (2025-06-16)


### Features

* Allow skipping the publish ([#183](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/183)) ([5ae5be3](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/5ae5be3ee45f72617d16c29b1fe6333397988bad))

## [0.37.0](https://github.com/NVIDIA-NeMo/FW-CI-templates/compare/v0.36.1...v0.37.0) (2025-06-11)


### Features

* Add initial github repo template ([#180](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/180)) ([a949ef0](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/a949ef08be0c67422c3ec7d98d626a8f862f445d))
* Support build secrets ([#165](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/165)) ([aae98b7](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/aae98b78f569837e580055232f61d0fbc2d48bfc))


### Bug Fixes

* Correct references to repo after org move ([#181](https://github.com/NVIDIA-NeMo/FW-CI-templates/issues/181)) ([b18f5a1](https://github.com/NVIDIA-NeMo/FW-CI-templates/commit/b18f5a1cee592e129e6d3eb2a0f608544b59c2e2))

## [0.36.1](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.36.0...v0.36.1) (2025-06-03)


### Bug Fixes

* Empty commit message ([#178](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/178)) ([dedc794](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/dedc79412f4467c11eeffa3b9afbac3ca537279c))

## [0.36.0](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.35.0...v0.36.0) (2025-06-03)


### Features

* Add close inactive issue pr template ([#174](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/174)) ([4036420](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/403642042ad89e2b7fc730cea3e94ea912f1dc9a))
* Allow gpg signing ([#176](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/176)) ([413f01e](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/413f01e2c705a2ce964cbf1d2ce02665ec623b7f))
* Allow overriding pr metadata ([#175](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/175)) ([586fd6b](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/586fd6bf80e6c90c2e81f4079a5471a60249a276))

## [0.35.0](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.34.0...v0.35.0) (2025-06-02)


### Features

* Flag for enabling pull cache ([#172](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/172)) ([6cff542](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/6cff5421341ffe2c20312f1af4c1bb66fa0e8ab7))

## [0.34.0](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.33.0...v0.34.0) (2025-05-29)


### Features

* Update release_library to have create-gh-release be optional ([#170](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/170)) ([258bc1f](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/258bc1f72c02facebb363fe421a049c040cdec08))

## [0.33.0](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.32.0...v0.33.0) (2025-05-28)


### Features

* Update release workflow to use latest publish wheel workflow ([#168](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/168)) ([81ccfd5](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/81ccfd5ad0c36023aadf0191820d7205207ab83d))

## [0.32.0](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.31.0...v0.32.0) (2025-05-27)


### Features

* Add ability to build pypi wheel using uv ([#166](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/166)) ([5e59741](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/5e597419e2b6fca5a92a6b5a80a34ad888a38c0b))

## [0.31.0](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.30.0...v0.31.0) (2025-05-16)


### Features

* Update cherry-pick to use "cp" to pass the semantic PR check ([#163](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/163)) ([2adab04](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/2adab042916722ae254f3c2610d75c12404fa0c8))

## [0.30.0](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.29.0...v0.30.0) (2025-05-13)


### Features

* Allow a docker build to target a stage ([#161](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/161)) ([639cdc5](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/639cdc58b54abadb0e6f79d26f8683290c92cea4))
* Ensure cherry-picks are signed ([#160](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/160)) ([6ec9a26](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/6ec9a26626943ddd27572e4087a739893c4b0bee))

## [0.29.0](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.28.0...v0.29.0) (2025-05-08)


### Features

* Update has-azure-credentials description ([#158](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/158)) ([b55ccb2](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/b55ccb21585f7f6830577af4e66b498b1edcf813))

## [0.28.0](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.27.1...v0.28.0) (2025-05-02)


### Features

* checkout submodules recursively before building ([#154](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/154)) ([77f4c1e](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/77f4c1ea74ad3b7ff324021c0efea8f0607c4d87))

## [0.27.1](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.27.0...v0.27.1) (2025-04-22)


### Bug Fixes

* Add branch name to bump workflow ([#152](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/152)) ([74d4897](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/74d48975a7c92f30546b851b8b81a41bb150620e))

## [0.27.0](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.26.0...v0.27.0) (2025-04-21)


### Features

* Use custom cache-from ([#150](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/150)) ([154a24d](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/154a24d89c9d9601adbbd6d91a6a075b8e6b9390))

## [0.26.0](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.25.2...v0.26.0) (2025-04-17)


### Features

* Support registry cache ([#148](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/148)) ([b6d0175](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/b6d017500881281cd81545f1631efcf5a2db1da4))

## [0.25.2](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.25.1...v0.25.2) (2025-04-08)


### Bug Fixes

* Use correct ref for code-freeze ([#146](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/146)) ([2cee199](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/2cee199cd28f6739f820a4ab9c1cd2efab2e476e))

## [0.25.1](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.25.0...v0.25.1) (2025-04-07)


### Bug Fixes

* Version ([#144](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/144)) ([14bc0cd](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/14bc0cd5c1ee664484ee2270645fcf4009ff2e5e))

## [0.25.0](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.24.3...v0.25.0) (2025-04-07)


### Features

* Support hatchling for code-freeze ([#142](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/142)) ([aa1fecc](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/aa1fecc1f77888951c4758049cc7927d65c2db6a))

## [0.24.3](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.24.2...v0.24.3) (2025-04-07)


### Bug Fixes

* Environment ([#140](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/140)) ([e7c93e2](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/e7c93e2768d5681adb2c75e2b20efc5792c0d594))

## [0.24.2](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.24.1...v0.24.2) (2025-04-07)


### Bug Fixes

* Input instead secret ([#138](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/138)) ([9714040](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/97140404755d3552a47d171cf6cab3466cf53264))

## [0.24.1](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.24.0...v0.24.1) (2025-04-07)


### Bug Fixes

* Code-freeze environment ([#136](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/136)) ([61d4e92](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/61d4e92c3d1eadde390a4d0c573495734bc1a3a1))

## [0.24.0](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.23.0...v0.24.0) (2025-04-07)


### Features

* Allow PAT for code-freeze ([#134](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/134)) ([fa60306](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/fa6030653685031a0b8d77359211e568db1a5450))

## [0.23.0](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.22.7...v0.23.0) (2025-03-06)


### Features

* Support hatch ([#131](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/131)) ([5893564](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/5893564793e828be04d15465b2ffdffd19fb3e77))

## [0.22.7](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.22.6...v0.22.7) (2025-02-24)


### Bug Fixes

* Regrex parser of cherry-pick automation ([#129](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/129)) ([3bb3dc1](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/3bb3dc1b9c595bada0b1fb13119cabf17d555cdd))

## [0.22.6](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.22.5...v0.22.6) (2025-02-19)


### Bug Fixes

* Testpypi url for dry-runs ([#126](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/126)) ([34891f2](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/34891f2cc4e81507d1223762c42e23d663282952))

## [0.22.5](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.22.4...v0.22.5) (2025-02-19)


### Bug Fixes

* Consistent naming of secrets ([#124](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/124)) ([f86821b](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/f86821b87c07bf0666d071338d39566db5665e32))

## [0.22.4](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.22.3...v0.22.4) (2025-02-17)


### Bug Fixes

* Release workflow ([#122](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/122)) ([17084fd](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/17084fd567a10def72799a7d76a02426f9cbf8db))

## [0.22.3](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.22.2...v0.22.3) (2025-02-17)


### Bug Fixes

* Flow of build wheel workflow ([#120](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/120)) ([124fcf8](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/124fcf83f72084441dbd37ed4788161f34464668))

## [0.22.2](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.22.1...v0.22.2) (2025-02-17)


### Bug Fixes

* Bump release workflow ([#118](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/118)) ([0f6ed5d](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/0f6ed5dcc864b05b63212403ce790a4a35ae0066))

## [0.22.1](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.22.0...v0.22.1) (2025-02-17)


### Bug Fixes

* Build release-ref ([#116](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/116)) ([2b55c47](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/2b55c47194546342c0c1a1b02ff8bc51ff0be451))

## [0.22.0](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.21.6...v0.22.0) (2025-02-17)


### Features

* Code freeze dry run ([#114](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/114)) ([7895abe](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/7895abed04480588b1d85c1bed143ec9b0f65316))

## [0.21.6](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.21.5...v0.21.6) (2025-02-12)


### Bug Fixes

* Code-freeze ([fda9e7e](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/fda9e7e1958b096537fb0a5a77702b23183e3613))

## [0.21.5](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.21.4...v0.21.5) (2025-02-10)


### Bug Fixes

* Env var ([#110](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/110)) ([a6c82ef](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/a6c82ef02f306f36e6ab7485acca28ff2c08ca18))

## [0.21.4](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.21.3...v0.21.4) (2025-02-10)


### Bug Fixes

* In-place bump ([#108](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/108)) ([19315e0](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/19315e037a9dbdd33d9873000ba44d2b4cfe813c))

## [0.21.3](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.21.2...v0.21.3) (2025-02-08)


### Bug Fixes

* Remove binary ([#106](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/106)) ([619801a](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/619801a2775e1fd6fd974a332a9698f7dbfe863b))

## [0.21.2](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.21.1...v0.21.2) (2025-02-08)


### Bug Fixes

* Remove `run_id` ([#104](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/104)) ([d84582c](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/d84582cda9198fc89d0c30d2ec18643e9a61e1a0))

## [0.21.1](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.21.0...v0.21.1) (2025-02-08)


### Bug Fixes

* Install `yq` ([#102](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/102)) ([f50f0f8](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/f50f0f824607ce58da52653084dbc670cebb4017))

## [0.21.0](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.20.1...v0.21.0) (2025-02-08)


### Features

* Bump yaml file ([#100](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/100)) ([e1467ec](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/e1467ece5a49833dc623eeb4a425414bcac89dda))

## [0.20.1](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.20.0...v0.20.1) (2025-02-02)


### Bug Fixes

* Twine in release workflow ([#98](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/98)) ([5ac6d36](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/5ac6d36b49007cb6a6d8c61785e41f4c63c70c9a))

## [0.20.0](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.19.1...v0.20.0) (2025-02-02)


### Features

* Build wheel public infra ([#94](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/94)) ([3c6b8f9](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/3c6b8f941ee358ca69f09697b5123658803e7172))

## [0.19.1](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.19.0...v0.19.1) (2025-01-22)


### Bug Fixes

* **bump-file:** Add label to PR ([#95](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/95)) ([a6ab06a](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/a6ab06a448def4439c22d198aff822b5ff0bc649))

## [0.19.0](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.18.4...v0.19.0) (2025-01-22)


### Features

* Bump file workflow ([#92](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/92)) ([354d2ff](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/354d2fff70509693831a16f9fd10086f19a83caf))

## [0.18.4](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.18.3...v0.18.4) (2025-01-03)


### Bug Fixes

* Send alert only on success ([#89](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/89)) ([159c79c](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/159c79c6f3356a6b14bdf0450602fdfcf5a63238))

## [0.18.3](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.18.2...v0.18.3) (2025-01-03)


### Bug Fixes

* Parse payload ([#87](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/87)) ([2c808e8](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/2c808e8d8122eb427a0f751a121d07197c43a5ab))

## [0.18.2](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.18.1...v0.18.2) (2024-12-21)


### Bug Fixes

* Add base branch to release workflow ([#85](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/85)) ([cfeda3a](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/cfeda3aaba3f89e3b8a4ddc5bb033c92411a90e6))

## [0.18.1](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.18.0...v0.18.1) (2024-12-20)


### Bug Fixes

* Payload of release ([#83](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/83)) ([5a69c63](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/5a69c633c81ffcb77515b9097b1afbdc225c9bb1))

## [0.18.0](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.17.4...v0.18.0) (2024-12-20)


### Features

* Allow building without cache ([#80](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/80)) ([3356d23](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/3356d23dc2b0c5cde6653120c439c22df0c7702b))

## [0.17.4](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.17.3...v0.17.4) (2024-12-20)


### Bug Fixes

* Format notification message ([#79](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/79)) ([c0fc979](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/c0fc979100c81a22f49d6ded4e6801d991a50861))
* gh release ([#77](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/77)) ([eb7b819](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/eb7b81984dbd00467540599b50df23fd0fca2de7))

## [0.17.3](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.17.2...v0.17.3) (2024-12-11)


### Bug Fixes

* Branch name ([#74](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/74)) ([6e205ab](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/6e205abef2bb98812f4ff89a5ef7fd6e56349d85))

## [0.17.2](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.17.1...v0.17.2) (2024-12-11)


### Bug Fixes

* Branch name ([#72](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/72)) ([362f954](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/362f954e7d6582bc00f0ede289373677234787b9))

## [0.17.1](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.17.0...v0.17.1) (2024-12-11)


### Bug Fixes

* Bump version of Slack ([#70](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/70)) ([8516287](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/8516287e5022ca1a8e1e0754d842bb6d81b0d0d7))

## [0.17.0](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.16.0...v0.17.0) (2024-12-11)


### Features

* Remove actor barrier ([#68](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/68)) ([c83c6c7](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/c83c6c7e43d5a4927ab7520a258fa19f8539b51d))

## [0.16.0](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.15.1...v0.16.0) (2024-12-11)


### Features

* Allow code-freeze on any commit ([#66](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/66)) ([61b1605](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/61b1605c52c9de69f545a2cc962fc9f71006d2da))

## [0.15.1](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.15.0...v0.15.1) (2024-12-11)


### Bug Fixes

* Escape payload during release ([#64](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/64)) ([7372f66](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/7372f6668595ef32ce6444f5401e70f06637c3cb))

## [0.15.0](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.14.0...v0.15.0) (2024-11-27)


### Features

* Allow dry-run of release ([#62](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/62)) ([f50e61e](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/f50e61ebb84c4b811705ebe97cc247ebe22bb591))

## [0.14.0](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.13.0...v0.14.0) (2024-11-18)


### Features

* Enable other file types (format) copyright checks ([#57](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/57)) ([5920070](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/5920070b61a591f79484ac53181e8a26e777ab3a))

## [0.13.0](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.12.3...v0.13.0) (2024-11-18)


### Features

* Add `semantic-pr` ([#58](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/58)) ([038858a](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/038858a6b0ea67cf06419720b4fa59ea099ca089))

## [0.12.3](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.12.2...v0.12.3) (2024-11-15)


### Bug Fixes

* Dependencies of release workflow ([#54](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/54)) ([863b43d](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/863b43dc1eaccad64d16a75bc10441e0c1b78175))

## [0.12.2](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.12.1...v0.12.2) (2024-11-14)


### Bug Fixes

* Pull installed version ([#53](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/53)) ([a5a2a28](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/a5a2a289b26d3febf8282509b12b9808300a440a))
* Release library workflow ([#51](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/51)) ([083715f](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/083715f400d775205d79141175195382418a49dd))

## [0.12.1](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.12.0...v0.12.1) (2024-11-14)


### Bug Fixes

* Use `release-ref` for GH release ([#49](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/49)) ([617a29d](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/617a29d8e7b3bb4c6f56a081a07c9f284d8c5a93))

## [0.12.0](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.11.0...v0.12.0) (2024-11-14)


### Features

* Add `devN` to semver ([#47](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/47)) ([bed4ef2](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/bed4ef238f9feb71a6c7e6471ceec75894203765))

## [0.11.0](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.10.0...v0.11.0) (2024-11-08)


### Features

* Automation to bump dockerfile ([#45](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/45)) ([2999ca8](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/2999ca84333bb6bb948bc3635c26bc25229897ac))

## [0.10.0](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.9.2...v0.10.0) (2024-11-08)


### Features

* Release workflow ([#16](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/16)) ([d6502c5](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/d6502c5113fa9f3fdb8d035770d9332f096950e7))


### Bug Fixes

* Notification output for release ([#44](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/44)) ([21f39f7](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/21f39f721f9e37e9ea42c01aea80e5cc78a449b8))

## [0.9.2](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.9.1...v0.9.2) (2024-11-08)


### Bug Fixes

* Notification only for dry-run (part 2) ([#41](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/41)) ([2c798f7](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/2c798f7a21228db355f79f264bf496a5936ec96d))

## [0.9.1](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.9.0...v0.9.1) (2024-11-08)


### Bug Fixes

* Notification only in for dry-run ([#39](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/39)) ([be5a3b4](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/be5a3b40c50773845579f27506c7d3e6f6f04ccb))

## [0.9.0](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.8.0...v0.9.0) (2024-11-08)


### Features

* Allow wheel build of specific ref ([#37](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/37)) ([285e411](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/285e4117604687e9d9d0dc1c5ca04d0dd3de36b7))

## [0.8.0](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.7.0...v0.8.0) (2024-11-07)


### Features

* Allow building specific ref ([#34](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/34)) ([b1c72c3](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/b1c72c3f0cff573f8f052895413528d1eb0a3829))

## [0.7.0](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.6.0...v0.7.0) (2024-11-07)


### Features

* Output name and version of wheel ([#31](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/31)) ([f3efeb7](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/f3efeb7543cddfa2538cfe9601dcc391c94c29f0))
* Send alert on failed workflow ([#33](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/33)) ([acac33d](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/acac33d05f09a512f70f834543e94dd9ec74035e))

## [0.6.0](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.5.0...v0.6.0) (2024-11-07)


### Features

* Add cherry pick workflow ([#29](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/29)) ([3cc12f9](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/3cc12f9f1085a8b085642cb127861d8d7d4de404))

## [0.5.0](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.4.0...v0.5.0) (2024-11-07)


### Features

* Action `Send Slack alert` ([#26](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/26)) ([738a898](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/738a89862e8f1072b9017419d3e2f89f91996fe3))


### Bug Fixes

* Use HEREDOC for version extraction ([#27](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/27)) ([26b50b1](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/26b50b1609d58847b883ae6ca5a85f82cb4792b7))

## [0.4.0](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.3.1...v0.4.0) (2024-11-07)


### Features

* Build, test, and publish a wheel ([#22](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/22)) ([52f538f](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/52f538f61d88ab240002b5a3eea28e1fca1c59d5))

## [0.3.1](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.3.0...v0.3.1) (2024-11-06)


### Bug Fixes

* Always run build workflows ([#23](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/23)) ([afd4380](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/afd4380b5c18a3e4566919833c67dbb8b30e3d8c))

## [0.3.0](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.2.1...v0.3.0) (2024-11-06)


### Features

* Output container URI from build workflow ([#20](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/20)) ([41d0fac](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/41d0fac62131b779a5e7a54db49cd26141608fac))

## [0.2.1](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.2.0...v0.2.1) (2024-11-06)


### Bug Fixes

* Use shell defaults ([#18](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/18)) ([2bf7f78](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/2bf7f788d351597d3c5159a312119689e81158eb))

## [0.2.0](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.1.0...v0.2.0) (2024-11-05)


### Features

* Add copyright check ([#14](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/14)) ([e5e97f9](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/e5e97f952964eb729680a4f24286e661a2258fd0))

## [0.1.0](https://github.com/NVIDIA/NeMo-FW-CI-templates/compare/v0.0.0...v0.1.0) (2024-11-04)


### Features

* Add release-please-config ([#8](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/8)) ([f4858dd](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/f4858dd8c9996369f4da4163edc9016e99a1884a))


### Bug Fixes

* Create PR ([#9](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/9)) ([7a65bf1](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/7a65bf19530362c545b47573ae8f151a63c592db))
* Sign-off ([#11](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/11)) ([b99e190](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/b99e190f652fc67c22ed0988532b35662b1ce11d))
* Sign-off ([#12](https://github.com/NVIDIA/NeMo-FW-CI-templates/issues/12)) ([86fe8cc](https://github.com/NVIDIA/NeMo-FW-CI-templates/commit/86fe8cca6e54b970eb1a49b20de5be1ccb0c1ced))
