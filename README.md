# yoonkiwoong.github.io

A minimal HTML-based blog repository containing all pages, styles, and written posts.

## Writing a post

Create a directory for the day under `content/posts/` and a numbered directory inside it, `1` for the first post of that day and `2` for the next. Inside that, create a directory for the language, `en` or `ko`, and put a single Markdown file in it:

```
content/posts/2026-12-18/1/en/Why I added RSS.md
```

The file name becomes the title, and the date and the title become the URL (`/post/2026-12-18/why-i-added-rss/`). When the title is in Korean, write the English words for the URL on the first line of the file:

```
<!-- slug: why-i-added-rss -->
```

To change a title, rename the file, change the slug line if there is one, and leave the directory as it is. Links to the old URL go to the new one. The published and updated dates shown on the page come from the directory's git history, not from its name.

Put images in the numbered directory, outside the language directories, and write their path as `../photo.png`. Both languages use the same image.

To add the other language, put its file in the other language directory. The Korean translation has `ko/` at the end of the URL (`/post/2026-12-18/why-i-added-rss/ko/`). When a post has both, each page shows a chip that links to the other one, and the post list, the homepage and the feed show the English translation. About works the same way: `content/about/en/about.md` and `content/about/ko/about.md`.

Push to `main` and GitHub Actions builds the site and deploys it to GitHub Pages. The design comes from the [design](https://github.com/yoonkiwoong/design) submodule, so clone with `--recurse-submodules`. To build locally, `pip install markdown` and run `python scripts/build.py` at the top of the repository; the output goes to `public/`.
