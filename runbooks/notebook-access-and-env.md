---
title: Notebook login, permissions and environments
service: notebooks
category: access
---
1. Redirect loops on login are usually an expired SSO session. Sign out of the SSO provider and retry.
2. Permission denied on a bucket or table means the notebook service identity lacks a grant; request it for the identity shown in the error.
3. Custom packages: install with pip into the user environment and restart the kernel. Pin versions in a requirements file in your project.
