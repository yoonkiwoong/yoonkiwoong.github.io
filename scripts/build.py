import html
import math
import re
import shutil
import struct
import subprocess
import markdown
from pathlib import Path
from datetime import datetime
from itertools import groupby
from urllib.parse import unquote
from markdown.treeprocessors import Treeprocessor

CONTENT_DIRECTORY = Path("content")
POSTS_DIRECTORY = Path("content/posts")
TEMPLATE_DIRECTORY = Path("templates")
STATIC_DIRECTORY = Path("static")
PUBLIC_DIRECTORY = Path("public")
# The design lives in the design submodule; the blog copies only the files a page loads
DESIGN_DIRECTORY = Path("design")
DESIGN_ASSETS = ["elements/design.css", "elements/design.js", "elements/toc.js", "elements/fonts", "blog/blog.css"]

MENU_ITEMS = {"About": "/about/", "Post": "/post/"}

SITE_LANGUAGE = "en"
# The directory name that holds a document in each language, and the name its language chip shows
LANGUAGE_NAMES = {"en": "English", "ko": "한국어"}

# A post lives in content/posts/YYYY-MM-DD/<number>/<language>/. The numbered directory never changes,
# so a new title or a translation keeps the published date.
POST_DIRECTORY_PATTERN = re.compile(r'(\d{4}-\d{2}-\d{2})/(\d+)')
# Published before slugs and language directories existed; their URLs stay /post/YYYY-MM-DD/
DATE_URL_DIRECTORIES = {"2025-11-16", "2025-11-17"}
# The build cannot translate, so a Korean title declares its slug on the first line: `<!-- slug: hangul-url-story -->`
SLUG_LINE = r'<!--\s*slug:\s*([a-z0-9]+(?:-[a-z0-9]+)*)\s*-->'
SLUG_PATTERN = re.compile(r'\A' + SLUG_LINE + r'\s*')
# Both read `git log -p --unified=0`. The slug must be in a hunk that starts at new line 1, so that
# a slug line shown in a code block does not count.
COMMITTED_SLUG_PATTERN = re.compile(r'^@@ -\S+ \+1(?:,\d+)? @@.*\n(?:-.*\n)*\+' + SLUG_LINE, re.MULTILINE)
COMMITTED_TITLE_PATTERN = re.compile(r'^\+\+\+ b/.*/(.+)\.md\t?$', re.MULTILINE)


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


# How every PNG and JPEG file starts. The name cannot tell: .jpeg and .JPG are images too.
PNG_START = b'\x89PNG'
JPEG_START = b'\xff\xd8'


# All translations share the images one level above the language directories
def copy_images(source_directory, target_directory):
    for file in source_directory.iterdir():
        if file.is_file() and file.read_bytes().startswith((PNG_START, JPEG_START)):
            shutil.copy(file, target_directory)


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
ALERT_CLASSES = {"NOTE": "info", "TIP": "info", "IMPORTANT": "warning", "WARNING": "warning", "CAUTION": "fail"}
ALERT_PATTERN = re.compile(r'<blockquote>\s*<p>\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]\s*')


def convert_alerts(converted_html):
    return ALERT_PATTERN.sub(
        lambda match: f'<blockquote class="callout {ALERT_CLASSES[match.group(1)]}">\n<p>', converted_html)


# design.js reads the language from pre[data-lang], not from the code element's class
CODE_BLOCK_PATTERN = re.compile(r'<pre><code class="language-([\w+-]+)">')


# A phone saves a photo the way its sensor sees it, and notes in EXIF how to turn it. From 5 up, it lies on its side.
def read_exif_orientation(exif):
    byte_order = "little" if exif.startswith(b'II') else "big"
    entries_start = int.from_bytes(exif[4:8], byte_order) + 2
    entry_count = int.from_bytes(exif[entries_start - 2:entries_start], byte_order)
    for entry in range(entries_start, entries_start + 12 * entry_count, 12):
        if int.from_bytes(exif[entry:entry + 2], byte_order) == 0x0112:
            return int.from_bytes(exif[entry + 8:entry + 10], byte_order)
    return 1


# The width and height a browser shows. Python has no image reader, and a library would be a new dependency.
def read_image_size(image_file):
    data = image_file.read_bytes()
    if data.startswith(PNG_START):
        return struct.unpack('>II', data[16:24])

    is_on_its_side = False
    position = len(JPEG_START) if data.startswith(JPEG_START) else len(data)
    while position < len(data):
        marker = data[position + 1]
        segment_end = position + 2 + int.from_bytes(data[position + 2:position + 4], "big")
        segment = data[position + 4:segment_end]
        if marker == 0xE1 and segment.startswith(b'Exif\0\0'):
            is_on_its_side = read_exif_orientation(segment[6:]) >= 5
        # C0 to CF start the picture and hold its size, except these three, which hold tables
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            height, width = struct.unpack('>HH', segment[1:5])
            return (height, width) if is_on_its_side else (width, height)
        position = segment_end
    raise SystemExit(f"Cannot read the size of {image_file}. Use a PNG or JPEG file.")


# The same as max-height of `p > img` in design.css
MAX_IMAGE_HEIGHT = 480


# The size lets the browser keep the space before an image arrives, so the text below does not move.
# Only images written in Markdown are here. An <img> written as HTML keeps the size its author gives it.
class ImageSizes(Treeprocessor):
    def __init__(self, image_directory):
        super().__init__()
        self.image_directory = image_directory

    def run(self, root):
        for parent in root.iter():
            for image in parent.findall("img"):
                source = image.get("src")
                if not source.startswith("../"):
                    continue
                width, height = read_image_size(self.image_directory / unquote(source.removeprefix("../")))
                image.set("width", str(width))
                image.set("height", str(height))
                # design.css gives `p > img` an automatic width, and Chrome keeps no space for that until the image arrives
                if parent.tag == "p":
                    shown_width = min(width, MAX_IMAGE_HEIGHT * width / height)
                    image.set("style", f"width: min(100%, {shown_width:.2f}px)")


# In the repository an image is one level above the document, and on the site it is next to the page
PARENT_IMAGE_PATTERN = re.compile(r'(<img\b[^>]*?\ssrc=")\.\./')


def convert_markdown_to_html(raw_text, image_directory, add_anchors=True):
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
    converter = markdown.Markdown(extensions=extensions, extension_configs=extension_configs)
    # 15 runs it after the inline step (20), which makes the img elements, and before the output is tidied (10)
    converter.treeprocessors.register(ImageSizes(image_directory), "image_sizes", 15)
    converted_html = converter.convert(convert_strikethrough(raw_text))
    converted_html = CODE_BLOCK_PATTERN.sub(r'<pre data-lang="\1"><code>', converted_html)
    converted_html = convert_alerts(converted_html)
    converted_html = PARENT_IMAGE_PATTERN.sub(r'\1', converted_html)
    # Markdown tables have no wrapper, so a wide one would push the whole page sideways on a phone
    converted_html = converted_html.replace('<table>', '<div class="table-scroll"><table>').replace('</table>', '</table></div>')
    return converted_html


# Another language adds its directory name to the URL even when it is the only translation.
# Adding an English translation later then does not change a URL that was already shared.
def make_language_url(url, language):
    return url if language == SITE_LANGUAGE else f"{url}{language}/"


def make_title_slug(title):
    slug = make_url_slug(title)
    return slug if slug.isascii() else ""


# All translations of a post share one slug. A declared slug comes before a title,
# so an English translation added later does not change the slug of a Korean post.
def extract_slug(post_files):
    declared_slugs = [match.group(1) for post_file in post_files if (match := SLUG_PATTERN.match(read_file(post_file)))]
    title_slugs = [make_title_slug(post_file.stem) for post_file in post_files]
    return next(filter(None, declared_slugs + title_slugs), "")


def render_template(template_name, context):
    template = read_file(TEMPLATE_DIRECTORY / template_name)
    for key, value in context.items():
        template = template.replace(f"{{{key}}}", str(value))
    return template


# aria_current is "page" on the page the menu item points to, and "true" on the pages below it.
# blog.css draws the mark from this attribute, so it needs no class of its own.
def render_menu(current_item, aria_current):
    return "\n                ".join(
        f'<li><a href="{url}"' + (f' aria-current="{aria_current}"' if item == current_item else "") + f'>{item}</a></li>'
        for item, url in MENU_ITEMS.items())


# urls holds the URL of each translation of one page
def render_language_chip(language, urls):
    return "".join(
        f'\n            <a class="chip" href="/{url}" lang="{other_language}">{LANGUAGE_NAMES[other_language]}</a>'
        for other_language, url in urls.items() if other_language != language)


def render_language_links(urls):
    if len(urls) < 2:
        return ""
    return "".join(
        f'\n    <link rel="alternate" hreflang="{language}" href="https://yoonkiwoong.github.io/{url}">'
        for language, url in [*urls.items(), ("x-default", urls[SITE_LANGUAGE])])


def extract_first_paragraph(content):
    match = re.search(r'<p>(.*?)</p>', content, re.DOTALL)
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


def read_translation(translation):
    content = convert_markdown_to_html(SLUG_PATTERN.sub('', read_file(translation["path"])), translation["path"].parent.parent)
    description = extract_first_paragraph(content) or translation["title"]
    return content, description


# The translation in the given language, or the only one there is
def get_translation(post, language=SITE_LANGUAGE):
    return post["translations"].get(language) or next(iter(post["translations"].values()))


# The word next to the icon says the same thing, so screen readers skip the icon
def read_icon(name):
    icon = read_file(DESIGN_DIRECTORY / "elements/icons" / f"{name}.svg")
    return icon.replace('<svg ', '<svg aria-hidden="true" ', 1)


# The hands in time-outline, which show three o'clock
CLOCK_HANDS = "M256 128v144h96"
CLOCK_CENTER = 256
HOUR_HAND_LENGTH = 80
MINUTE_HAND_LENGTH = 128


# A turn is the part of the whole circle that the hand has gone since twelve o'clock
def get_hand_end(turn, length):
    angle = turn * 2 * math.pi
    return f"{CLOCK_CENTER + length * math.sin(angle):.1f} {CLOCK_CENTER - length * math.cos(angle):.1f}"


# An Easter egg: the clock next to Published shows the time of the first commit of the post
def render_published_clock(published_time):
    clock = read_icon("time-outline")
    if not published_time:
        return clock
    minute_turn = published_time.minute / 60
    hour_turn = (published_time.hour % 12 + minute_turn) / 12
    hour_hand_end = get_hand_end(hour_turn, HOUR_HAND_LENGTH)
    minute_hand_end = get_hand_end(minute_turn, MINUTE_HAND_LENGTH)
    return clock.replace(CLOCK_HANDS, f"M{hour_hand_end}L{CLOCK_CENTER} {CLOCK_CENTER}L{minute_hand_end}")


def render_post(post, language, previous_post=None, next_post=None):
    translation = post["translations"][language]
    published_date, updated_date = post["published_date"], translation["updated_date"]
    urls = {translation_language: translation["url"] for translation_language, translation in post["translations"].items()}
    post_navigation = '<nav class="post-nav" aria-label="Post navigation">'

    if previous_post:
        previous_translation = get_translation(previous_post, language)
        post_navigation += (
            f'<a class="post-nav-prev" href="/{previous_translation["url"]}" rel="prev">'
            f'<span class="post-nav-label">← Previous</span>'
            f'<span class="post-nav-title">{html.escape(previous_translation["title"])}</span></a>'
        )

    if next_post:
        next_translation = get_translation(next_post, language)
        post_navigation += (
            f'<a class="post-nav-next" href="/{next_translation["url"]}" rel="next">'
            f'<span class="post-nav-label">Next →</span>'
            f'<span class="post-nav-title">{html.escape(next_translation["title"])}</span></a>'
        )

    post_navigation += '</nav>'

    content, description = read_translation(translation)
    escaped_title = html.escape(translation["title"])

    # A post that was never edited after publishing has no separate updated date to show
    updated_meta = ""
    if updated_date and updated_date != published_date:
        updated_meta = (
            '<li>'
            f'{read_icon("reload-outline")}'
            '<span>Updated</span>'
            f'<time datetime="{updated_date}">{updated_date}</time>'
            '</li>'
        )

    post_content = render_template("post.html", {
        "title": escaped_title,
        "content": content,
        "published_icon": render_published_clock(post["published_time"]),
        "published_date": published_date,
        "updated_meta": updated_meta,
        "post_nav": post_navigation
    })

    meta_tags = render_meta_tags(
        title=f"{translation['title']} | YOONKIWOONG",
        description=description,
        image_url="https://yoonkiwoong.github.io/static/og-image.jpg",
        url=f"https://yoonkiwoong.github.io/{translation['url']}",
        page_type="article"
    )

    return render_template("common.html", {
        "lang": language,
        "title": f"{escaped_title} | YOONKIWOONG",
        "menu": render_menu("Post", "true"),
        "language_chip": render_language_chip(language, urls),
        "language_links": render_language_links(urls),
        "content": post_content,
        "meta_tags": meta_tags,
        "canonical_url": f"https://yoonkiwoong.github.io/{translation['url']}"
    })


# Scoped to the directory, not the markdown file: git cannot commit an empty directory,
# so its first commit is when the post first landed. A file-scoped lookup would instead
# reset the time whenever the post is renamed, because --follow does not survive --reverse.
def get_published_time(post_directory):
    try:
        published_result = subprocess.run(
            ['git', 'log', '--format=%aI', '--reverse', '--', str(post_directory)],
            capture_output=True,
            text=True,
            check=True
        )
        published_time_iso = published_result.stdout.strip().split('\n')[0]
        return datetime.fromisoformat(published_time_iso)
    except (subprocess.CalledProcessError, ValueError):
        return None


# Scoped to the directories, so a new image in a post also counts as an update.
# The glob stops at the numbered directory's own files, so a change to one translation does not mark the others as updated.
def get_updated_date(post_directory, translation_directory):
    try:
        updated_result = subprocess.run(
            ['git', 'log', '-1', '--format=%aI', '--', str(translation_directory), f":(glob){post_directory}/*"],
            capture_output=True,
            text=True,
            check=True
        )
        updated_date_iso = updated_result.stdout.strip()
        updated_date = datetime.fromisoformat(updated_date_iso).strftime('%Y-%m-%d')
        return updated_date
    except (subprocess.CalledProcessError, ValueError):
        return None


# Every slug the post was committed with, so a link shared before a title change still works.
# --no-renames lists a renamed file as a new one, which keeps each old title in the log.
def get_old_slugs(post_directory, current_slug):
    log = subprocess.run(
        ['git', '-c', 'core.quotepath=false', 'log', '-p', '--unified=0', '--no-renames', '--format=', '--', str(post_directory)],
        capture_output=True,
        text=True
    ).stdout
    slugs = set(COMMITTED_SLUG_PATTERN.findall(log)) | set(map(make_title_slug, COMMITTED_TITLE_PATTERN.findall(log)))
    return sorted(slugs - {current_slug, ""})


def get_post_order(post):
    return post["published_date"], post["directory_date"], post["number"]


def get_post_year(post):
    return post["published_date"][:4]


def generate_about():
    about_directory = CONTENT_DIRECTORY / "about"
    about_files = {language: about_directory / language / "about.md" for language in LANGUAGE_NAMES}
    urls = {language: make_language_url("about/", language) for language, about_file in about_files.items() if about_file.exists()}

    for language, url in urls.items():
        content = convert_markdown_to_html(read_file(about_files[language]), about_directory, add_anchors=False)
        description = extract_first_paragraph(content) or "About YOONKIWOONG"

        meta_tags = render_meta_tags(
            title="About | YOONKIWOONG",
            description=description,
            image_url="https://yoonkiwoong.github.io/static/og-image.jpg",
            url=f"https://yoonkiwoong.github.io/{url}"
        )

        page_html = render_template("common.html", {
            "lang": language,
            "title": "About | YOONKIWOONG",
            "menu": render_menu("About", "page" if language == SITE_LANGUAGE else "true"),
            "language_chip": render_language_chip(language, urls),
            "language_links": render_language_links(urls),
            "content": content,
            "meta_tags": meta_tags,
            "canonical_url": f"https://yoonkiwoong.github.io/{url}"
        })

        write_file(PUBLIC_DIRECTORY / url / "index.html", page_html)
        copy_images(about_directory, PUBLIC_DIRECTORY / url)

    return list(urls.values())


# The Markdown files of each post, as {post directory: {language: file}}
def find_post_files():
    files_by_directory = {}
    for post_file in sorted(POSTS_DIRECTORY.rglob("*.md")):
        post_directory, language = post_file.parent.parent, post_file.parent.name
        if post_file.parent.relative_to(POSTS_DIRECTORY).as_posix() in DATE_URL_DIRECTORIES:
            post_directory, language = post_file.parent, SITE_LANGUAGE
        elif language not in LANGUAGE_NAMES or not POST_DIRECTORY_PATTERN.fullmatch(post_directory.relative_to(POSTS_DIRECTORY).as_posix()):
            raise SystemExit(f"{post_file} has no URL. Put it in content/posts/YYYY-MM-DD/<number>/<language>/, "
                             f"where the language is one of: {', '.join(LANGUAGE_NAMES)}.")

        post_files = files_by_directory.setdefault(post_directory, {})
        # Two files in one language directory would silently replace each other. Stop the build instead.
        if language in post_files:
            raise SystemExit(f"Two posts share {post_file.parent}: {post_files[language]} and {post_file}")
        post_files[language] = post_file
    return files_by_directory


def collect_posts():
    posts = []
    directory_by_url = {}
    for post_directory, post_files in find_post_files().items():
        directory = post_directory.relative_to(POSTS_DIRECTORY).as_posix()
        # In the order of LANGUAGE_NAMES, so that an English title comes first as the slug
        post_files = {language: post_files[language] for language in LANGUAGE_NAMES if language in post_files}

        if directory in DATE_URL_DIRECTORIES:
            directory_date, number, old_slugs = directory, 0, []
            post_url = f"post/{directory}/"
        else:
            slug = extract_slug(post_files.values())
            if not slug:
                raise SystemExit(f"{post_directory} has no URL. When the title is not in English, "
                                 "write <!-- slug: english-words --> on the first line.")
            directory_match = POST_DIRECTORY_PATTERN.fullmatch(directory)
            directory_date, number = directory_match.group(1), int(directory_match.group(2))
            old_slugs = get_old_slugs(post_directory, slug)
            post_url = f"post/{directory_date}/{slug}/"

        # Two posts with one URL would silently replace each other. Stop the build instead.
        if post_url in directory_by_url:
            raise SystemExit(f"Two posts share /{post_url}: {directory_by_url[post_url]} and {post_directory}")
        directory_by_url[post_url] = post_directory

        published_time = get_published_time(post_directory)
        posts.append({
            "directory_date": directory_date,
            "number": number,
            # Posts without git history (new posts before their first commit) fall back to the directory date
            "published_date": published_time.strftime('%Y-%m-%d') if published_time else directory_date,
            "published_time": published_time,
            "old_urls": [f"post/{directory_date}/{old_slug}/" for old_slug in old_slugs],
            "directory": post_directory,
            "translations": {
                language: {
                    "title": post_file.stem,
                    "updated_date": get_updated_date(post_directory, post_file.parent),
                    "url": make_language_url(post_url, language),
                    "path": post_file
                } for language, post_file in post_files.items()
            }
        })
    return sorted(posts, key=get_post_order, reverse=True)


def generate_posts(posts):
    for index, post in enumerate(posts):
        next_post = posts[index - 1] if index > 0 else None
        previous_post = posts[index + 1] if index < len(posts) - 1 else None

        for language, translation in post["translations"].items():
            page_directory = PUBLIC_DIRECTORY / translation["url"]
            write_file(page_directory / "index.html", render_post(post, language, previous_post, next_post))
            copy_images(post["directory"], page_directory)


# GitHub Pages has no redirect rules, so an old URL gets a page that forwards to the new one.
# Runs after generate_posts: an old URL that another post uses now stays with that post.
def write_redirect(old_url, new_url, title):
    redirect_file = PUBLIC_DIRECTORY / old_url / "index.html"
    if redirect_file.exists():
        return
    title = html.escape(title)
    write_file(redirect_file, f'''<!DOCTYPE html>
<html lang="en">
<meta charset="UTF-8">
<title>{title}</title>
<link rel="canonical" href="https://yoonkiwoong.github.io/{new_url}">
<meta http-equiv="refresh" content="0; url=/{new_url}">
<a href="/{new_url}">{title}</a>
</html>
''')


def generate_redirects(posts):
    write_redirect("archive/", "post/", "Post")
    for post in posts:
        for old_url in post["old_urls"]:
            for language, translation in post["translations"].items():
                write_redirect(make_language_url(old_url, language), translation["url"], translation["title"])


def generate_homepage(posts):
    if not posts:
        return

    latest_post = posts[0]
    previous_post = posts[1] if len(posts) > 1 else None
    language = SITE_LANGUAGE if SITE_LANGUAGE in latest_post["translations"] else next(iter(latest_post["translations"]))

    write_file(PUBLIC_DIRECTORY / "index.html", render_post(latest_post, language, previous_post))

    copy_images(latest_post["directory"], PUBLIC_DIRECTORY)


def generate_post_list(posts):
    list_content = "<h1>Post</h1>"

    for year, group in groupby(posts, key=get_post_year):
        list_content += f"<h2>{year}</h2><ul>"
        for post in group:
            translation = get_translation(post)
            list_content += f'<li><a href="/{translation["url"]}">{html.escape(translation["title"])}</a> | <small>{post["published_date"]}</small></li>'
        list_content += "</ul>"

    meta_tags = render_meta_tags(
        title="Post | YOONKIWOONG",
        description="All posts by YOONKIWOONG",
        image_url="https://yoonkiwoong.github.io/static/og-image.jpg",
        url="https://yoonkiwoong.github.io/post/"
    )

    list_html = render_template("common.html", {
        "lang": SITE_LANGUAGE,
        "title": "Post | YOONKIWOONG",
        "menu": render_menu("Post", "page"),
        "language_chip": "",
        "language_links": "",
        "content": list_content,
        "meta_tags": meta_tags,
        "canonical_url": "https://yoonkiwoong.github.io/post/"
    })
    write_file(PUBLIC_DIRECTORY / "post" / "index.html", list_html)


# Atom needs a time, and the pages show only dates, so every entry is dated at midnight UTC
def format_feed_date(date):
    return f"{date}T00:00:00Z"


def generate_feed(posts):
    entries = ""
    for post in posts:
        translation = get_translation(post)
        _, description = read_translation(translation)
        published_date = post["published_date"]
        # The id is the directory, not the URL: a new title changes the URL, and a reader
        # would then show the same post again as a new one
        entries += f'''
  <entry>
    <id>tag:yoonkiwoong.github.io,{post["directory_date"]}:{post["number"]}</id>
    <title>{html.escape(translation["title"])}</title>
    <link href="https://yoonkiwoong.github.io/{translation["url"]}"/>
    <published>{format_feed_date(published_date)}</published>
    <updated>{format_feed_date(translation["updated_date"] or published_date)}</updated>
    <summary>{html.escape(description)}</summary>
  </entry>'''

    latest_date = max(get_translation(post)["updated_date"] or post["published_date"] for post in posts)
    write_file(PUBLIC_DIRECTORY / "feed.xml", f'''<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <id>https://yoonkiwoong.github.io/</id>
  <title>YOONKIWOONG</title>
  <author><name>YOONKIWOONG</name></author>
  <link href="https://yoonkiwoong.github.io/"/>
  <link rel="self" href="https://yoonkiwoong.github.io/feed.xml"/>
  <updated>{format_feed_date(latest_date)}</updated>{entries}
</feed>
''')


def generate_sitemap(about_urls, posts):
    urls = ["", *about_urls, "post/"] + [translation["url"] for post in posts for translation in post["translations"].values()]
    locations = "\n".join(f"  <url><loc>https://yoonkiwoong.github.io/{url}</loc></url>" for url in urls)
    write_file(PUBLIC_DIRECTORY / "sitemap.xml", f'''<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
{locations}
</urlset>
''')
    write_file(PUBLIC_DIRECTORY / "robots.txt",
               "User-agent: *\nAllow: /\n\nSitemap: https://yoonkiwoong.github.io/sitemap.xml\n")


def main():
    initialize_directory(PUBLIC_DIRECTORY)
    copy_static_files()

    about_urls = generate_about()

    posts = collect_posts()
    generate_post_list(posts)

    generate_posts(posts)
    generate_redirects(posts)
    generate_homepage(posts)

    generate_feed(posts)
    generate_sitemap(about_urls, posts)

    print("Build Complete")


if __name__ == "__main__":
    main()
