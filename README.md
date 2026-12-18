# yoonkiwoong.github.io

A minimal HTML-based blog repository containing all pages, styles, and written posts.

## Writing a post

Create a folder under `content/posts/` named after the date, and put a single Markdown file in it:

```
content/posts/2025-11-16/Hello, world!.md
```

The folder name becomes the URL (`/post/2025-11-16/`) and the file name becomes the title, so neither is repeated inside the file. To publish a second post on the same day, or to give a post a URL that says what it is about, add a short slug after the date: `content/posts/2026-09-02-hangul-title-slugs/` becomes `/post/2026-09-02-hangul-title-slugs/`. Images placed in the same folder are copied next to the post. The published and updated dates shown on the page come from the folder's git history, not from its name.

Push to `main` and GitHub Actions builds the site and deploys it to GitHub Pages. The design comes from the [design](https://github.com/yoonkiwoong/design) submodule, so clone with `--recurse-submodules`. To build locally, `pip install markdown` and run `python build.py`; the output goes to `public/`.
