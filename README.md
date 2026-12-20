# vx-mirrors

> Permanent binary archive for [vx](https://github.com/vx-org/vx) provider downloads.

[vx-org](https://github.com/vx-org) · [vx Core](https://github.com/vx-org/vx) · [Documentation](https://vx-org.github.io/vx/) · [Releases](https://github.com/vx-org/mirrors/releases)

## Why This Exists

Some upstream release sources are unreliable or temporary:

- Official download sites (for example, `ffmpeg.org`) host only the **latest** build
- Third-party mirrors occasionally go offline or change URL layouts
- GitHub releases from smaller projects can be deleted or renamed by maintainers
- Older versions disappear when projects retain only recent releases

This repository **permanently archives versioned upstream assets** under namespaced GitHub Release tags, so `vx` can reproducibly download pinned tool versions even after upstream sources rotate.

## Design

```text
vx provider (provider.star)
    │
    │  download_url → github_asset_url("vx-org", "mirrors", "ffmpeg-8.1.1", asset)
    ▼
vx-org/mirrors  GitHub Releases
    │
    │  tag: <tool>-<version>   (e.g. ffmpeg-8.1.1, witr-0.3.1)
    │  assets: unmodified upstream binaries + checksums
    ▼
  Permanent archive (releases are never deleted)
```

### Mirror Tag Format

Each tool release uses a namespaced tag (`<tool>-<version>`) to avoid cross-tool tag collisions:

| Tool | Mirror Tag Pattern | Example |
| --- | --- | --- |
| `ffmpeg` | `ffmpeg-{version}` | `ffmpeg-8.1.1` |
| `witr` | `witr-{version}` | `witr-0.3.1` |
| `<tool>` | `<tool>-{version}` | Declared by `mirrors/<tool>/sync.yml` |

### Sync Configuration

Each mirrored tool is declared in `mirrors/<tool>/sync.yml` with:

- **Upstream source** (GitHub owner/repo or upstream feed, tag prefix, pre-release policy)
- **Asset patterns** to archive per platform (with optional normalized naming)
- **`keep_versions: 0`** to archive every synced version permanently

## Mirrored Tools (130 configurations)

This repository currently maintains **130** tool mirror definitions under [`mirrors/`](mirrors/). Highlights across categories:

| Category | Representative Tools (`mirrors/<tool>/sync.yml`) |
| --- | --- |
| **Language Runtimes** | [`node`](mirrors/node/sync.yml), [`python`](mirrors/python/sync.yml), [`go`](mirrors/go/sync.yml), [`rust`](mirrors/rust/sync.yml), [`bun`](mirrors/bun/sync.yml), [`deno`](mirrors/deno/sync.yml), [`java`](mirrors/java/sync.yml), [`dotnet`](mirrors/dotnet/sync.yml), [`zig`](mirrors/zig/sync.yml) |
| **Package & Env Managers** | [`uv`](mirrors/uv/sync.yml), [`pnpm`](mirrors/pnpm/sync.yml), [`yarn`](mirrors/yarn/sync.yml), [`conda`](mirrors/conda/sync.yml), [`conan`](mirrors/conan/sync.yml), [`vcpkg`](mirrors/vcpkg/sync.yml), [`rez`](mirrors/rez/sync.yml), [`mise`](mirrors/mise/sync.yml) |
| **Build Systems** | [`cmake`](mirrors/cmake/sync.yml), [`ninja`](mirrors/ninja/sync.yml), [`meson`](mirrors/meson/sync.yml), [`just`](mirrors/just/sync.yml), [`task`](mirrors/task/sync.yml), [`xmake`](mirrors/xmake/sync.yml), [`protoc`](mirrors/protoc/sync.yml), [`llvm`](mirrors/llvm/sync.yml), [`sccache`](mirrors/sccache/sync.yml) |
| **DevOps & Cloud** | [`kubectl`](mirrors/kubectl/sync.yml), [`helm`](mirrors/helm/sync.yml), [`terraform`](mirrors/terraform/sync.yml), [`podman`](mirrors/podman/sync.yml), [`k3d`](mirrors/k3d/sync.yml), [`k9s`](mirrors/k9s/sync.yml), [`awscli`](mirrors/awscli/sync.yml), [`azcli`](mirrors/azcli/sync.yml), [`gcloud`](mirrors/gcloud/sync.yml) |
| **Quality & Security** | [`ruff`](mirrors/ruff/sync.yml), [`biome`](mirrors/biome/sync.yml), [`oxlint`](mirrors/oxlint/sync.yml), [`golangci-lint`](mirrors/golangci-lint/sync.yml), [`trivy`](mirrors/trivy/sync.yml), [`grype`](mirrors/grype/sync.yml), [`gitleaks`](mirrors/gitleaks/sync.yml), [`cosign`](mirrors/cosign/sync.yml) |
| **CLI & Media Utilities** | [`ffmpeg`](mirrors/ffmpeg/sync.yml), [`imagemagick`](mirrors/imagemagick/sync.yml), [`ripgrep`](mirrors/ripgrep/sync.yml), [`fd`](mirrors/fd/sync.yml), [`jq`](mirrors/jq/sync.yml), [`yq`](mirrors/yq/sync.yml), [`gh`](mirrors/gh/sync.yml), [`witr`](mirrors/witr/sync.yml), [`7zip`](mirrors/7zip/sync.yml) |

Browse [`mirrors/`](mirrors/) for the complete, authoritative list of all 130 sync configurations, and [GitHub Releases](https://github.com/vx-org/mirrors/releases) for currently published mirror tags.

## Adding a New Tool

1. Create `mirrors/<toolname>/sync.yml`:

```yaml
tool: mytool
upstream:
  type: github_release
  owner: upstream-owner
  repo: upstream-repo
  tag_prefix: "v"          # strip "v" from tag to get version
  include_prerelease: false
  assets:
    - pattern: "mytool-{version}-linux-amd64.tar.gz"
      platforms: [linux/x64]
    - pattern: "mytool-{version}-windows-amd64.zip"
      platforms: [windows/x64]

tag_prefix: "mytool-"      # mirror tag prefix
keep_versions: 0           # 0 = archive all versions permanently
license: MIT
source_url: https://github.com/upstream-owner/upstream-repo
```

2. Open a PR — `.github/workflows/tests.yml` validates the sync configuration, and `.github/workflows/sync.yml` runs on merge.
3. Update the corresponding `vx` provider's `download_url` in [`vx-org/vx`](https://github.com/vx-org/vx) to reference `vx-org/mirrors`.

## Sync Schedule

- **Nightly** at 02:00 UTC — detects new upstream releases automatically
- **Manual trigger** — `Actions → Sync Mirrors → Run workflow` (supports targeting a single tool, dry-run, or force re-sync)

## Using in vx Providers

```python
# In your provider.star:
load("@vx//stdlib:github.star", "make_fetch_versions", "github_asset_url")

# Fetch available versions from our mirror tags
fetch_versions = make_fetch_versions("vx-org", "mirrors", tag_prefix = "ffmpeg-")

# Download from our mirror
def download_url(ctx, version):
    asset = "ffmpeg-{}-win64-lgpl.zip".format(version)
    return github_asset_url("vx-org", "mirrors", "ffmpeg-" + version, asset)
```

## License

Binary files published in Releases remain under their original upstream licenses and are archived without modification. See each tool's `mirrors/<tool>/sync.yml` for the upstream license and canonical `source_url`.
