"""
EPUB creation utilities and simple database-driven EPUB exporter.

This module provides helpers to convert between plain text and simple
HTML paragraphs, and a create_epub function that builds an EPUB file
from title and chapter tuples. The module also contains a small script
section that reads novels and chapters from a PostgreSQL database and
generates EPUB files for each novel.
"""

import html
import os

from ebooklib import epub

from novel.helpers import html_to_text, safe_filename, text_to_html  # one shared copy


def create_epub(
    title: str,
    chapters: list[tuple[str, str]],
    novel_image: str | None = None,
    description: str | None = None,
):
    """
    Create an EPUB file from a title and an iterable of chapters.

    Args:
        title (str): Title of the book / EPUB filename (without extension).
        chapters (iterable): Sequence of (chapter_title, chapter_content) tuples.
                             chapter_content may be plain text or HTML.

    Side effects:
        Writes an EPUB file named '{title}.epub' to the current working directory.
    """
    os.makedirs("ebooks", exist_ok=True)
    book = epub.EpubBook()
    book.set_title(title)
    book.set_language("en")
    if description:
        des = epub.EpubHtml(
            title="Description", file_name="description.xhtml", lang="en"
        )
        des.content = f"<h1>Description</h1>{description}"
        book.add_item(des)
        book.toc.append(epub.Link("description.xhtml", "Description", "description"))
        book.spine.append(des)
    try:
        if novel_image:
            with open(f"./media/{novel_image}", "rb") as img_file:
                book.set_cover(novel_image, img_file.read())

    except Exception as e:
        print(f"Could not set cover image: {e}")

    for i, (chapter_title, chapter_content) in enumerate(chapters):
        if "window.pubfuturetag" in chapter_content:
            chapter_content = text_to_html(html_to_text(chapter_content))
        chapter = epub.EpubHtml(
            title=chapter_title, file_name=f"chap_{i + 1}.xhtml", lang="en"
        )
        chapter.content = f"<h1>{html.escape(chapter_title)}</h1>{chapter_content}"
        book.add_item(chapter)
        book.toc.append(
            epub.Link(f"chap_{i + 1}.xhtml", chapter_title, f"chap_{i + 1}")
        )
        book.spine.append(chapter)

    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    filename = safe_filename(title, "epub")
    epub.write_epub(f"./ebooks/{filename}", book, {})
    print(f"Created EPUB: {filename}")


def main():
    """
    Main script to export novels and chapters from a PostgreSQL database
    into individual EPUB files.
    """
    import psycopg2
    from decouple import config

    psql = psycopg2.connect(
        host=config("DB_HOST", default="localhost"),
        database=config("DB_NAME"),
        user=config("DB_USER"),
        password=config("DB_PASSWORD"),
        port=config("DB_PORT", default="5432"),
    )
    cursor = psql.cursor()

    cursor.execute(
        "SELECT id, title, novel_image, description FROM novel_novel ORDER BY id DESC"
    )
    novels = cursor.fetchall()

    for id, novel_title, novel_image, description in novels:
        cursor.execute(
            "SELECT title, content FROM novel_chapter WHERE novel_id = %s ORDER BY num",
            (id,),
        )

        chapters = cursor.fetchall()
        create_epub(novel_title, chapters, novel_image, description)

    cursor.close()
    psql.close()


if __name__ == "__main__":
    main()
