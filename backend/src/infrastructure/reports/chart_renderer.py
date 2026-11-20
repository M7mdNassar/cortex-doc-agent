import asyncio
import base64
import io

import structlog

from src.domain.value_objects.content_block import ChartBlock

logger = structlog.get_logger(__name__)


class ChartRenderer:
    """Matplotlib → SVG → base64 data URI.

    Colors come from the DesignSpec so charts match the document palette.
    Runs in a thread — matplotlib isn't async-safe.
    """

    def __init__(self, palette: dict[str, str], font_family: str) -> None:
        self.palette = palette
        self.font_family = font_family

    async def render(self, block: ChartBlock) -> str:
        return await asyncio.to_thread(self._render_sync, block)

    def _render_sync(self, block: ChartBlock) -> str:
        try:
            import matplotlib

            matplotlib.use("Agg")
            import matplotlib.pyplot as plt

            plt.rcParams["font.family"] = self.font_family
            fig, ax = plt.subplots(figsize=(7, 3.5), dpi=150)

            colors = [
                self.palette["primary"],
                self.palette["secondary"],
                self.palette["accent"],
                self.palette["muted"],
            ] * 10

            if block.chart_type == "bar":
                ax.bar(block.labels, block.values, color=colors[: len(block.labels)])
            elif block.chart_type == "line":
                ax.plot(
                    block.labels,
                    block.values,
                    color=self.palette["primary"],
                    marker="o",
                    linewidth=2,
                )
                ax.fill_between(
                    range(len(block.labels)),
                    block.values,
                    color=self.palette["primary"],
                    alpha=0.08,
                )
            elif block.chart_type == "pie":
                ax.pie(
                    block.values,
                    labels=block.labels,
                    autopct="%1.1f%%",
                    colors=colors[: len(block.values)],
                )

            if block.chart_type != "pie":
                ax.set_title(block.title, fontsize=11, color=self.palette["text"])
                if block.x_label:
                    ax.set_xlabel(block.x_label, fontsize=9)
                if block.y_label:
                    ax.set_ylabel(block.y_label, fontsize=9)
                ax.spines[["top", "right"]].set_visible(False)
                ax.tick_params(labelsize=8)
                ax.grid(axis="y", alpha=0.3, linestyle="--")

            buf = io.BytesIO()
            fig.tight_layout()
            fig.savefig(buf, format="svg", bbox_inches="tight")
            plt.close(fig)

            b64 = base64.b64encode(buf.getvalue()).decode("ascii")
            return f"data:image/svg+xml;base64,{b64}"

        except Exception as e:
            logger.error(f"Chart rendering failed for {block.title}: {e}")
            return ""
