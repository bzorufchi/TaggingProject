# logger.py
import logging

logging.basicConfig(
    level=logging.INFO,  # یا DEBUG برای جزئیات بیشتر
    format="%(asctime)s [%(levelname)s] %(name)s - %(message)s"
)

logger = logging.getLogger("app")
