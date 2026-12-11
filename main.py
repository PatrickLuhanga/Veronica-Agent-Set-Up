"""Entry point: welcome banner and chat loop."""

from rich.console import Console
from rich.panel import Panel

import agent

console = Console()


def main() -> None:
    console.print(
        Panel.fit(
            "[bold cyan]Veronica[/bold cyan]\n[dim]AI Desktop Assistant — local Ollama[/dim]",
            title="Welcome",
            border_style="cyan",
        )
    )
    console.print(
        "[dim]Tip: run as Administrator for full process tools. Ctrl+C to exit.[/dim]\n"
    )

    try:
        while True:
            user_input = input("You: ")
            reply = agent.run(user_input)
            console.print(f"\n[green]Veronica:[/green] {reply}\n")
    except KeyboardInterrupt:
        console.print("\n[dim]Goodbye.[/dim]")


if __name__ == "__main__":
    main()
