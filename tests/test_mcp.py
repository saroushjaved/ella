import asyncio
import io
import json
import os
import sys

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from ella import catalog as c
from ella import mcp, worker


def test_live_client(db, vault, tmp_path):
    private = tmp_path / "secret"
    private.mkdir()
    (private / "private.txt").write_text("privateonly")
    c.add_source(db, private)
    key = c.add_source(db, vault, True)
    sample = vault / "long.txt"
    sample.write_text("prefix " + ("lengthy " * 3000))
    worker.scan(db)
    private_key = c.search(db, "privateonly")[0]["id"]

    async def roundtrip():
        server = StdioServerParameters(
            command=sys.executable,
            args=["-m", "ella.mcp"],
            env={"ELLA_HOME": os.environ["ELLA_HOME"]},
        )
        async with stdio_client(server) as (rd, wr), ClientSession(rd, wr) as session:
            hello = await session.initialize()
            assert hello.server_info.name == "ella"
            tools = await session.list_tools()
            assert len(tools.tools) == 9 and all(t.annotations.read_only_hint for t in tools.tools)

            async def invoke(name, **args):
                result = await session.call_tool(name, args)
                assert not result.is_error, result
                return json.loads(result.content[0].text)

            assert (await invoke("list_sources"))["items"] == []
            c.share(db, key, True)
            assert len((await invoke("list_sources"))["items"]) == 1
            assert (await invoke("search_documents", query="privateonly"))["items"] == []
            denied = await session.call_tool("read_document", {"document_id": private_key})
            assert denied.is_error and "privateonly" not in str(denied)
            notes = await invoke("search_notes", query="labbook")
            assert len(notes["items"]) == 1
            doc = notes["items"][0]
            assert doc["file"] == "résumé.md" and "March" in doc["location"]
            assert str(vault) not in str(notes)
            arg = {"document_id": doc["document_id"]}
            detail = await invoke("get_document_metadata", **arg)
            assert detail["properties"]["aliases"] == ["résumé", "labbook"]
            backlinks = await invoke("get_backlinks", **arg)
            assert backlinks["items"][0]["file"] == "Links.md"
            assert "capacitor" in (await invoke("read_page", **arg, page=1))["parts"][0]["text"]
            text = await invoke("parse_document", **arg)
            assert text["parts"][0]["location"] == doc["location"]
            assert (await invoke("search_handwriting", query="capacitor"))["items"] == []
            longid = (await invoke("search_documents", query="lengthy"))["items"][0]["document_id"]
            read = await invoke("read_document", document_id=longid)
            assert read["next"] == {"part": 1, "offset": mcp.CHARS}
            assert sum(len(x["text"]) for x in read["parts"]) == mcp.CHARS
            assert (await invoke("read_document", document_id=longid, **read["next"]))["parts"]
            first_page = await invoke("read_page", document_id=longid, page=1)
            assert first_page["next"] == {"page": 1, "offset": mcp.CHARS}
            page = first_page
            combined = page["parts"][0]["text"]
            while page["next"]:
                page = await invoke("read_page", document_id=longid, **page["next"])
                combined += page["parts"][0]["text"]
            assert combined == sample.read_text().strip()
            c.share(db, key, False)
            assert (await session.call_tool("read_document", arg)).is_error
            assert (await invoke("search_notes", query="labbook"))["items"] == []
            assert (await invoke("list_sources"))["items"] == []

    asyncio.run(roundtrip())


def test_bounded_and_invalid_frames():
    rd = io.BytesIO(b"bad\n" + b"x" * (mcp.MAX_IN + 1) + b"\n")
    wr = io.BytesIO()
    mcp.serve(rd, wr)
    assert [json.loads(x)["error"]["code"] for x in wr.getvalue().splitlines()] == [-32700, -32700]


@pytest.mark.parametrize(
    "name,args",
    [
        ("read_document", {"document_id": "../../file"}),
        ("read_page", {"document_id": "a" * 32, "page": True}),
        ("read_document", {"document_id": "a" * 32, "path": "test"}),
        ("search_documents", {"query": "ok", "limit": 100}),
        ("search_notes", {"query": "  "}),
        ("list_sources", {"offset": -1}),
        ("parse_document", {"document_id": "a" * 32, "command": "run"}),
    ],
)
def test_invalid_arguments(name, args):
    with pytest.raises(ValueError):
        mcp.validate(name, args)
