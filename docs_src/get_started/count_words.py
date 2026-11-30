import shlex

from pydantic import BaseModel

import fastsandbox
from fastsandbox import Context, FastSandbox

app = FastSandbox("tutorial")


class WordCount(BaseModel):
    text: str
    words: int


@app.task(kit="shell", timeout="5m")
async def count_words(ctx: Context, text: str) -> WordCount:
    """Counts the words of a text with `wc`, run in the sandbox."""
    command = f"printf '%s\\n' {shlex.quote(text)} | wc -w"
    output = await ctx.sandbox.exec(command, check=True)
    return WordCount(text=text, words=int(output.stdout))


if __name__ == "__main__":
    print(fastsandbox.run(count_words, text="one two three"))
