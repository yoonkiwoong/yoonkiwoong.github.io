import html
import re
import shutil
import subprocess
import markdown
from pathlib import Path
from datetime import datetime
from itertools import groupby

CONTENT_DIRECTORY = Path("content")
POSTS_DIRECTORY = Path("content/posts")
TEMPLATE_DIRECTORY = Path("templates")
STATIC_DIRECTORY = Path("static")
PUBLIC_DIRECTORY = Path("public")
# The design lives in the design submodule; the blog copies only the files a page loads
DESIGN_DIRECTORY = Path("design")
DESIGN_ASSETS = ["elements/design.css", "elements/design.js", "elements/fonts", "blog/blog.css"]

# Language declared per document as `<!-- lang: ko -->`; unmarked documents fall back to SITE_LANGUAGE
SITE_LANGUAGE = "ko"
LANGUAGE_PATTERN = re.compile(r'<!--\s*lang:\s*(en|ko)\s*-->\s*')

# A post lives in content/posts/YYYY-MM-DD/<number>/ and declares its slug on the first line as
# `<!-- slug: why-i-added-rss -->`. The folder never changes, so a new title or slug keeps the git dates.
POST_FOLDER_PATTERN = re.compile(r'(\d{4}-\d{2}-\d{2})/(\d+)')
SLUG_LINE = r'<!--\s*slug:\s*([a-z0-9]+(?:-[a-z0-9]+)*)\s*-->'
SLUG_PATTERN = re.compile(SLUG_LINE + r'\s*')
# In `git log -p --unified=0`, a hunk that starts at new line 1. Only the first line counts, so a post
# that shows a slug line in a code block does not gain an old slug.
COMMITTED_SLUG_PATTERN = re.compile(r'^@@ -\S+ \+1(?:,\d+)? @@.*\n(?:-.*\n)*\+' + SLUG_LINE, re.MULTILINE)
# Published before slugs existed; their URLs stay /post/YYYY-MM-DD/
DATE_URL_FOLDERS = {"2025-11-16", "2025-11-17"}


def initialize_directory(path):
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True, exist_ok=True)


def write_file(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding='utf-8')


def read_file(path):
    return path.read_text(encoding='utf-8')


def copy_static_files():
    if STATIC_DIRECTORY.exists():
        shutil.copytree(STATIC_DIRECTORY, PUBLIC_DIRECTORY / "static")
    for asset in DESIGN_ASSETS:
        source = DESIGN_DIRECTORY / asset
        target = PUBLIC_DIRECTORY / "static" / "design" / source.name
        if source.is_dir():
            shutil.copytree(source, target)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(source, target)


def copy_assets(source_directory, target_directory):
    for image_file in source_directory.glob("*.[jp][pn]g"):
        shutil.copy(image_file, target_directory)


def make_url_slug(text):
    text = text.lower()
    text = re.sub(r'[^\w\s-]', '', text)
    return re.sub(r'[-\s]+', '-', text).strip('-')


# Python-Markdown has no GFM strikethrough; code spans and fences keep their tildes
STRIKETHROUGH_PATTERN = re.compile(r'~~(?=\S)(.+?)(?<=\S)~~')
CODE_PATTERN = re.compile(r'(```.*?```|`[^`\n]*`)', re.DOTALL)


def convert_strikethrough(raw_text):
    parts = CODE_PATTERN.split(raw_text)
    return ''.join(part if part.startswith('`') else STRIKETHROUGH_PATTERN.sub(r'<del>\1</del>', part)
                   for part in parts)


# GFM alerts stay blockquotes and only gain the callout color (rules/DESIGN.md, Callout)
ALERT_CLASSES = {"NOTE": "info", "TIP": "info", "IMPORTANT": "warn", "WARNING": "warn", "CAUTION": "fail"}
ALERT_PATTERN = re.compile(r'<blockquote>\s*<p>\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]\s*')


def convert_alerts(converted_html):
    return ALERT_PATTERN.sub(
        lambda match: f'<blockquote class="callout {ALERT_CLASSES[match.group(1)]}">\n<p>', converted_html)


# design.js reads the language from pre[data-lang], not from the code element's class
CODE_BLOCK_PATTERN = re.compile(r'<pre><code class="language-([\w+-]+)">')


def convert_markdown_to_html(raw_text, add_anchors=True):
    # sane_lists: a switch between - and 1. starts a new list, as on GitHub; without it the two merge
    # and the items at the seam get wrapped in paragraphs, which widens their spacing
    extensions = ['fenced_code', 'tables', 'footnotes', 'sane_lists']
    extension_configs = {}
    if add_anchors:
        # toc gives each heading an id from its plain text, so inline markup no longer leaks into the id.
        # Its own slugify would change existing anchors, so make_url_slug keeps them as they were.
        # An empty marker keeps a literal [TOC] in a post as text instead of a table of contents.
        extensions.append('toc')
        extension_configs['toc'] = {'slugify': lambda text, separator: make_url_slug(text), 'marker': ''}
    converted_html = markdown.markdown(convert_strikethrough(raw_text),
                                       extensions=extensions, extension_configs=extension_configs)
    converted_html = CODE_BLOCK_PATTERN.sub(r'<pre data-lang="\1"><code>', converted_html)
    converted_html = convert_alerts(converted_html)
    # Markdown tables have no wrapper, so a wide one would push the whole page sideways on a phone
    converted_html = converted_html.replace('<table>', '<div class="table-scroll"><table>').replace('</table>', '</table></div>')
    return converted_html


def extract_language(raw_text):
    match = LANGUAGE_PATTERN.search(raw_text)
    language = match.group(1) if match else SITE_LANGUAGE
    return language, LANGUAGE_PATTERN.sub('', raw_text, count=1)


def extract_slug(raw_text):
    match = SLUG_PATTERN.match(raw_text)
    return match.group(1) if match else None


def render_template(template_name, context):
    template = read_file(TEMPLATE_DIRECTORY / template_name)
    for key, value in context.items():
        template = template.replace(f"{{{key}}}", str(value))
    return template


def extract_first_paragraph(content_html):
    match = re.search(r'<p>(.*?)</p>', content_html, re.DOTALL)
    if match:
        text = re.sub(r'<[^>]+>', '', match.group(1))
        # Decode entities so the result is plain text, escaped again at the output boundary
        text = html.unescape(text)
        text = re.sub(r'\s+', ' ', text)
        return text.strip()
    return ""


def render_meta_tags(title, description, image_url, url, page_type="website"):
    title = html.escape(title)
    description = html.escape(description)
    return f'''<meta name="description" content="{description}">
    <meta property="og:title" content="{title}">
    <meta property="og:description" content="{description}">
    <meta property="og:image" content="{image_url}">
    <meta property="og:url" content="{url}">
    <meta property="og:type" content="{page_type}">'''


def render_post(post, previous_post=None, next_post=None, published_date=None, updated_date=None):
    post_navigation = '<nav class="post-nav" aria-label="Post navigation">'

    if previous_post:
        post_navigation += (
            f'<a class="post-nav-prev" href="/{previous_post["url"]}" rel="prev">'
            f'<span class="post-nav-label">← Previous</span>'
            f'<span class="post-nav-title">{html.escape(previous_post["title"])}</span></a>'
        )

    if next_post:
        post_navigation += (
            f'<a class="post-nav-next" href="/{next_post["url"]}" rel="next">'
            f'<span class="post-nav-label">Next →</span>'
            f'<span class="post-nav-title">{html.escape(next_post["title"])}</span></a>'
        )

    post_navigation += '</nav>'

    language, raw_body = extract_language(SLUG_PATTERN.sub('', read_file(post["path"]), count=1))
    post_body = convert_markdown_to_html(raw_body)
    escaped_title = html.escape(post["title"])

    # A post that was never edited after publishing has no separate updated date to show
    updated_meta = ""
    if updated_date and updated_date != published_date:
        updated_meta = (
            '<li>'
            '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 12a8 8 0 0 1-14 5.3M4 12a8 8 0 0 1 14-5.3"/><path d="M18 3v4h-4M6 21v-4h4"/></svg>'
            '<span>Updated</span>'
            f'<time datetime="{updated_date}">{updated_date}</time>'
            '</li>'
        )

    post_content = render_template("post.html", {
        "title": escaped_title,
        "content": post_body,
        "published_date": published_date or "",
        "updated_meta": updated_meta,
        "post_nav": post_navigation
    })

    description = extract_first_paragraph(post_body) or post["title"]
    meta_tags = render_meta_tags(
        title=f"{post['title']} | YOONKIWOONG",
        description=description,
        image_url="https://yoonkiwoong.github.io/static/og-image.jpg",
        url=f"https://yoonkiwoong.github.io/{post['url']}",
        page_type="article"
    )

    return render_template("common.html", {
        "lang": language,
        "title": f"{escaped_title} | YOONKIWOONG",
        "content": post_content,
        "meta_tags": meta_tags,
        "canonical_url": f"https://yoonkiwoong.github.io/{post['url']}"
    })


# Scoped to the directory, not the markdown file: git cannot commit an empty directory,
# so its first commit is when the post first landed. A file-scoped lookup would instead
# reset the date whenever the post is renamed, because --follow does not survive --reverse.
def get_published_date(post_directory):
    try:
        published_result = subprocess.run(
            ['git', 'log', '--format=%aI', '--reverse', '--', str(post_directory)],
            capture_output=True,
            text=True,
            check=True
        )
        published_date_iso = published_result.stdout.strip().split('\n')[0]
        published_date = datetime.fromisoformat(published_date_iso).strftime('%Y-%m-%d')
        return published_date
    except (subprocess.CalledProcessError, ValueError):
        return None


# Directory-scoped so edits to a post's assets (e.g. replacing an image) also count as updates
def get_updated_date(post_directory):
    try:
        updated_result = subprocess.run(
            ['git', 'log', '-1', '--format=%aI', '--', str(post_directory)],
            capture_output=True,
            text=True,
            check=True
        )
        updated_date_iso = updated_result.stdout.strip()
        updated_date = datetime.fromisoformat(updated_date_iso).strftime('%Y-%m-%d')
        return updated_date
    except (subprocess.CalledProcessError, ValueError):
        return None


# Every slug the post was ever committed with, so a link shared before a title change still works
def get_old_slugs(post_directory, current_slug):
    try:
        log_result = subprocess.run(
            ['git', 'log', '-p', '--unified=0', '--format=', '--', str(post_directory)],
            capture_output=True,
            text=True,
            check=True
        )
    except subprocess.CalledProcessError:
        return []
    return sorted(set(COMMITTED_SLUG_PATTERN.findall(log_result.stdout)) - {current_slug})


# Posts published on the same day follow their folder order, so the later number is the newer post
def get_post_order(post):
    return post["published_date"], post["folder_date"], post["number"]


def get_post_year(post):
    return post["published_date"][:4]


def generate_about():
    about_file = CONTENT_DIRECTORY / "about" / "about.md"
    if not about_file.exists():
        return

    language, raw_body = extract_language(read_file(about_file))
    content_html = convert_markdown_to_html(raw_body, add_anchors=False)
    description = extract_first_paragraph(content_html) or "About YOONKIWOONG"

    meta_tags = render_meta_tags(
        title="About | YOONKIWOONG",
        description=description,
        image_url="https://yoonkiwoong.github.io/static/og-image.jpg",
        url="https://yoonkiwoong.github.io/about/"
    )

    page_html = render_template("common.html", {
        "lang": language,
        "title": "About | YOONKIWOONG",
        "content": content_html,
        "meta_tags": meta_tags,
        "canonical_url": "https://yoonkiwoong.github.io/about/"
    })

    output_directory = PUBLIC_DIRECTORY / "about"
    output_directory.mkdir(parents=True, exist_ok=True)
    copy_assets(about_file.parent, output_directory)
    write_file(output_directory / "index.html", page_html)


def collect_posts():
    posts = []
    post_file_by_folder = {}
    post_file_by_url = {}
    for post_file in POSTS_DIRECTORY.rglob("*.md"):
        post_directory = post_file.parent
        folder = post_directory.relative_to(POSTS_DIRECTORY).as_posix()
        slug = extract_slug(read_file(post_file))

        if folder in DATE_URL_FOLDERS:
            folder_date, number = folder, 0
            post_url = f"post/{folder}/"
        else:
            folder_match = POST_FOLDER_PATTERN.fullmatch(folder)
            if not folder_match or not slug:
                raise SystemExit(
                    f"{post_file} has no URL. Put the post in content/posts/YYYY-MM-DD/<number>/ "
                    "and write <!-- slug: lowercase-english-words --> on its first line."
                )
            folder_date, number = folder_match.group(1), int(folder_match.group(2))
            post_url = f"post/{folder_date}/{slug}/"

        # Dates and old slugs are read per folder, so two posts in one folder would mix them
        if folder in post_file_by_folder:
            raise SystemExit(
                f"Two posts share one folder: {post_file_by_folder[folder]} and {post_file}. "
                "Give each post its own numbered folder."
            )
        post_file_by_folder[folder] = post_file

        # Two posts with one URL would write the same index.html and the later one would silently
        # replace the earlier. Stop the build instead.
        if post_url in post_file_by_url:
            raise SystemExit(
                f"Two posts would share /{post_url}: "
                f"{post_file_by_url[post_url]} and {post_file}. "
                "Give one of them another slug."
            )
        post_file_by_url[post_url] = post_file

        posts.append({
            "title": post_file.stem,
            "folder_date": folder_date,
            "number": number,
            # Posts without git history (new posts before their first commit) fall back to the folder date
            "published_date": get_published_date(post_directory) or folder_date,
            "updated_date": get_updated_date(post_directory),
            "url": post_url,
            "old_urls": [f"post/{folder_date}/{old_slug}/" for old_slug in get_old_slugs(post_directory, slug)],
            "path": post_file
        })
    return sorted(posts, key=get_post_order, reverse=True)


def generate_posts(posts):
    for index, post in enumerate(posts):
        next_post = posts[index - 1] if index > 0 else None
        previous_post = posts[index + 1] if index < len(posts) - 1 else None

        post_html = render_post(post, previous_post, next_post, 
                                post["published_date"], post["updated_date"])

        post_directory = PUBLIC_DIRECTORY / post["url"]
        write_file(post_directory / "index.html", post_html)

        copy_assets(post["path"].parent, post_directory)


# GitHub Pages serves files only and has no redirect rules, so each old URL gets its own page.
# Runs after generate_posts: when another post now uses an old slug, that post keeps the URL.
def generate_redirects(posts):
    for post in posts:
        new_url = f"/{post['url']}"
        for old_url in post["old_urls"]:
            redirect_file = PUBLIC_DIRECTORY / old_url / "index.html"
            if redirect_file.exists():
                continue
            title = html.escape(post["title"])
            write_file(redirect_file, f'''<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <title>{title} | YOONKIWOONG</title>
    <link rel="canonical" href="https://yoonkiwoong.github.io{new_url}">
    <meta http-equiv="refresh" content="0; url={new_url}">
</head>
<body>
    <p><a href="{new_url}">{title}</a></p>
</body>
</html>
''')


def generate_index(posts):
    if not posts:
        return

    latest_post = posts[0]
    previous_post = posts[1] if len(posts) > 1 else None

    index_html = render_post(latest_post, previous_post=previous_post, next_post=None,
                             published_date=latest_post["published_date"],
                             updated_date=latest_post["updated_date"])

    write_file(PUBLIC_DIRECTORY / "index.html", index_html)

    copy_assets(latest_post["path"].parent, PUBLIC_DIRECTORY)


def generate_archive(posts):
    archive_content = "<h1>Archive</h1>"

    for year, group in groupby(posts, key=get_post_year):
        archive_content += f"<h2>{year}</h2><ul>"
        for post in group:
            archive_content += f'<li><a href="/{post["url"]}">{html.escape(post["title"])}</a> | <small>{post["published_date"]}</small></li>'
        archive_content += "</ul>"

    meta_tags = render_meta_tags(
        title="Archive | YOONKIWOONG",
        description="Archive of all posts by YOONKIWOONG",
        image_url="https://yoonkiwoong.github.io/static/og-image.jpg",
        url="https://yoonkiwoong.github.io/archive/"
    )

    archive_html = render_template("common.html", {
        "lang": SITE_LANGUAGE,
        "title": "Archive | YOONKIWOONG",
        "content": archive_content,
        "meta_tags": meta_tags,
        "canonical_url": "https://yoonkiwoong.github.io/archive/"
    })
    write_file(PUBLIC_DIRECTORY / "archive" / "index.html", archive_html)


def main():
    initialize_directory(PUBLIC_DIRECTORY)
    copy_static_files()

    generate_about()

    posts = collect_posts()
    generate_archive(posts)

    generate_posts(posts)
    generate_redirects(posts)
    generate_index(posts)

    print("Build Complete")


if __name__ == "__main__":
    main()
