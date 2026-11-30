import asyncio, sys, tempfile, os
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

here = os.path.dirname(os.path.abspath(__file__))


async def main():
    tmp = os.path.join(tempfile.mkdtemp(), "hero.json")
    params = StdioServerParameters(command=sys.executable, args=[os.path.join(here, "server.py")])
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            tools = await s.list_tools()
            print("tools:", len(tools.tools))

            async def call(tool, /, **kw):
                res = await s.call_tool(tool, kw)
                print(f"-- {tool}:", "ERROR" if res.isError else "ok", "|", res.content[0].text[:300].replace("\n", " / "))
                return res

            await call("spine_create_skeleton", path=tmp, width=100, height=200)
            await call("spine_add_bone", path=tmp, name="hip", parent="root", length=20, y=50)
            await call("spine_add_bone", path=tmp, name="arm", parent="hip", length=30, x=10, rotation=45)
            await call("spine_add_slot", path=tmp, name="arm-slot", bone="arm", attachment="arm")
            await call("spine_add_region_attachment", path=tmp, slot="arm-slot", name="arm", width=30, height=10)
            await call("spine_add_animation", path=tmp, name="wave")
            await call("spine_set_bone_keyframes", path=tmp, animation="wave", bone="arm", timeline="rotate",
                       keyframes=[{"time": 1, "value": 30}, {"time": 0, "value": 0}, {"time": 2, "value": 0}])
            await call("spine_retime_animation", path=tmp, animation="wave", factor=0.5)
            await call("spine_update_bone", path=tmp, name="arm", properties={"rotation": 0, "length": 40})
            await call("spine_summary", path=tmp)
            await call("spine_bone_tree", path=tmp)
            await call("spine_validate", path=tmp)
            await call("spine_remove_bone", path=tmp, name="hip")
            await call("spine_validate", path=tmp)
            await call("spine_remove_bone", path=tmp, name="root")  # expected error
            await call("spine_get_animation", path=tmp, animation="nope")  # expected error


asyncio.run(main())
