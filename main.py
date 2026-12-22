import uvicorn
from loguru import logger

from app.config import config
from app.controllers.base import is_loopback_host

if __name__ == "__main__":
    if not is_loopback_host(config.listen_host) and not config.app.get("api_key"):
        logger.warning(
            "api_key is not set in config.toml, "
            "API requests from other hosts will be rejected"
        )
    logger.info(
        "start server, docs: http://127.0.0.1:" + str(config.listen_port) + "/docs"
    )
    uvicorn.run(
        app="app.asgi:app",
        host=config.listen_host,
        port=config.listen_port,
        reload=config.reload_debug,
        log_level="warning",
    )
