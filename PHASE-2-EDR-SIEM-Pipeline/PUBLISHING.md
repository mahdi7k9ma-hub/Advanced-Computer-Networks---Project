# Publish Phase 2 to GitHub

Copy or stage **only this `phase2/` folder** in the repository. It includes the report, scripts, setup files, small evaluation captures, and the compact detector. Keep their relative paths together.

```bash
git add -- phase2
git diff --cached --stat
```

If your repository keeps the existing directory layout, use `git add -- net-F/phase2` instead. Review the staged files, then commit and push through your usual GitHub workflow.

The intentional model asset is `phase2/model/unsw-seed-5009-inference.pt`, under 300 KiB. It is the only checkpoint that normal use needs. The full Phase 1 training checkpoint is about 161 MiB and can stay local. Keep datasets, downloaded images, virtual environments, generated runs, private keys, and API credentials outside Git. The included [.gitignore](.gitignore) covers the usual local artifacts. [GitHub large-file limits](https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-large-files-on-github)

If you also want to distribute the original training checkpoint for research reproducibility, attach it to a GitHub Release as an optional asset. Its checksum and provenance are in the [model notes](model/README.md). [GitHub Releases](https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases)
