"""Build the AZ/EN interest forms from their reviewed HTML templates."""
from _competition_pages import ROOT, cli, render_page


def page(lang: str) -> str:
    return render_page("complex-topics-apply", lang, ROOT).decode("utf-8")


def main() -> None:
    cli(("complex-topics-apply",))


if __name__ == "__main__":
    main()
