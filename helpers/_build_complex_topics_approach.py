"""Build the AZ/EN working-plan pages from reviewed HTML templates."""
from _competition_pages import ROOT, cli, render_page


def page_html(lang: str) -> str:
    return render_page("complex-topics-approach", lang, ROOT).decode("utf-8")


def main() -> None:
    cli(("complex-topics-approach",))


if __name__ == "__main__":
    main()
