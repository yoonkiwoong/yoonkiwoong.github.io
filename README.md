# yoonkiwoong.github.io

A minimal HTML-based blog repository containing all pages, styles, and written posts.

## Writing a post

Create a folder for the day under `content/posts/` and a numbered folder inside it, `1` for the first post of that day and `2` for the next. Put a single Markdown file in the numbered folder:

```
content/posts/2026-12-18/1/Why I added RSS.md
```

The file name becomes the title, and the date and the title become the URL (`/post/2026-12-18/why-i-added-rss/`). When the title is in Korean, write the English words for the URL on the first line of the file:

```
<!-- slug: why-i-added-rss -->
```

To change a title, rename the file, change the slug line if there is one, and leave the folder as it is. Links to the old URL go to the new one. Images placed in the same folder are copied next to the post. The published and updated dates shown on the page come from the folder's git history, not from its name.

Push to `main` and GitHub Actions builds the site and deploys it to GitHub Pages. The design comes from the [design](https://github.com/yoonkiwoong/design) submodule, so clone with `--recurse-submodules`. To build locally, `pip install markdown` and run `python build.py`; the output goes to `public/`.
