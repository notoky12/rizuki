# keep_alive.py
import asyncio
from aiohttp import web

async def handle(request):
    return web.Response(text="Bot is alive!")

def keep_alive():
    app = web.Application()
    app.router.add_get("/", handle)
    runner = web.AppRunner(app)

    async def start_server():
        await runner.setup()
        site = web.TCPSite(runner, "0.0.0.0", 8080)
        await site.start()
        print("Keep-alive server running on port 8080")

    loop = asyncio.get_event_loop()
    loop.create_task(start_server())

    print("hai sayang")