import logging
import re
from typing import Optional

from telegram import Update, ReplyKeyboardMarkup, ReplyKeyboardRemove
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    ConversationHandler,
    filters,
)

# ---------------------------------
# LOGGING
# ---------------------------------
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

# ---------------------------------
# BOT TOKEN
# ---------------------------------
import os
BOT_TOKEN = os.getenv("BOT_TOKEN")

if not BOT_TOKEN:
    raise ValueError("BOT_TOKEN enviorment variable is missing.")

# ---------------------------------
# SERVICE SETTINGS
# ---------------------------------
SERVICES = {
    "Epoxy / Flake": {
        "min_rate": 4.00,
        "max_rate": 5.50,
        "materials_pct": 0.20,
        "labor_pct": 0.25,
        "overhead_pct": 0.10,
        "minimum_total": 1200.00,
    },
    "Metallic Epoxy": {
        "min_rate": 6.00,
        "max_rate": 9.00,
        "materials_pct": 0.22,
        "labor_pct": 0.28,
        "overhead_pct": 0.10,
        "minimum_total": 1200.00,
    },
    "Solid Color Epoxy": {
        "min_rate": 3.00,
        "max_rate": 4.00,
        "materials_pct": 0.18,
        "labor_pct": 0.22,
        "overhead_pct": 0.10,
        "minimum_total": 1200.00,
    },
    "Grind & Seal": {
        "min_rate": 3.50,
        "max_rate": 5.00,
        "materials_pct": 0.12,
        "labor_pct": 0.30,
        "overhead_pct": 0.10,
        "minimum_total": 1200.00,
    },
    "Resin Bound": {
        "min_rate": 8.00,
        "max_rate": 14.00,
        "materials_pct": 0.35,
        "labor_pct": 0.22,
        "overhead_pct": 0.10,
        "minimum_total": 1800.00,
    },
    "Rubber Bound": {
        "min_rate": 9.00,
        "max_rate": 16.00,
        "materials_pct": 0.32,
        "labor_pct": 0.24,
        "overhead_pct": 0.10,
        "minimum_total": 1800.00,
    },
}

DEPOSIT_TO_BOOK = 0.20
DEPOSIT_AT_INSTALL = 0.40
DEPOSIT_ON_COMPLETION = 0.40

# ---------------------------------
# STATES
# ---------------------------------
(
    CUSTOMER_NAME,
    PROJECT_ADDRESS,
    SERVICE_TYPE,
    SQFT,
    RATE,
    PROJECT_NOTES,
    CONFIRM_QUOTE,
) = range(7)

# ---------------------------------
# HELPERS
# ---------------------------------
def format_currency(value: float) -> str:
    return f"${value:,.2f}"


def clean_number(text: str) -> Optional[float]:
    """
    Accepts inputs like:
    550
    550.5
    $5.50
    1,200
    1,200.75
    """
    if not text:
        return None

    cleaned = text.strip().replace(",", "")
    cleaned = cleaned.replace("$", "")
    cleaned = cleaned.lower().replace("sqft", "").strip()

    # Keep digits, decimal point, and minus sign
    cleaned = re.sub(r"[^0-9.\-]", "", cleaned)

    try:
        return float(cleaned)
    except ValueError:
        return None


def calculate_quote(service_name: str, sqft: float, rate: float):
    service = SERVICES[service_name]

    base_price = sqft * rate
    materials = base_price * service["materials_pct"]
    labor = base_price * service["labor_pct"]
    overhead = base_price * service["overhead_pct"]

    raw_total = base_price + materials + labor + overhead
    minimum_total = service["minimum_total"]
    final_total = max(raw_total, minimum_total)
    minimum_applied = final_total > raw_total
    minimum_uplift = final_total - raw_total if minimum_applied else 0.0

    to_book = final_total * DEPOSIT_TO_BOOK
    at_install = final_total * DEPOSIT_AT_INSTALL
    on_completion = final_total * DEPOSIT_ON_COMPLETION

    gross_profit_before_overhead = final_total - materials - labor
    estimated_net_after_overhead = final_total - materials - labor - overhead

    return {
        "base_price": round(base_price, 2),
        "materials": round(materials, 2),
        "labor": round(labor, 2),
        "overhead": round(overhead, 2),
        "raw_total": round(raw_total, 2),
        "final_total": round(final_total, 2),
        "minimum_applied": minimum_applied,
        "minimum_total": round(minimum_total, 2),
        "minimum_uplift": round(minimum_uplift, 2),
        "to_book": round(to_book, 2),
        "at_install": round(at_install, 2),
        "on_completion": round(on_completion, 2),
        "gross_profit_before_overhead": round(gross_profit_before_overhead, 2),
        "estimated_net_after_overhead": round(estimated_net_after_overhead, 2),
    }


def build_quote_preview(data: dict) -> str:
    customer_name = data["customer_name"]
    project_address = data["project_address"]
    service_type = data["service_type"]
    sqft = data["sqft"]
    rate = data["rate"]
    notes = data["project_notes"]

    quote = calculate_quote(service_type, sqft, rate)

    lines = [
        "AMARA COATINGS BOT",
        "PROJECT QUOTE",
        "",
        f"Customer: {customer_name}",
        f"Address: {project_address}",
        f"Service: {service_type}",
        f"Square Footage: {sqft:,.2f} sqft",
        f"Rate: {format_currency(rate)} / sqft",
        f"Project Notes: {notes}",
        "",
        "PRICING BREAKDOWN",
        f"Base Price: {format_currency(quote['base_price'])}",
        f"Materials: {format_currency(quote['materials'])}",
        f"Labor: {format_currency(quote['labor'])}",
        f"Overhead: {format_currency(quote['overhead'])}",
        f"Raw Total: {format_currency(quote['raw_total'])}",
    ]

    if quote["minimum_applied"]:
        lines.extend([
            "Minimum Job Total Applied: Yes",
            f"Minimum Total: {format_currency(quote['minimum_total'])}",
            f"Minimum Uplift: {format_currency(quote['minimum_uplift'])}",
        ])
    else:
        lines.append("Minimum Job Total Applied: No")

    lines.extend([
        "",
        "FINAL QUOTE",
        f"Total Quote: {format_currency(quote['final_total'])}",
        "",
        "PAYMENT SCHEDULE",
        f"20% to Book: {format_currency(quote['to_book'])}",
        f"40% at Install: {format_currency(quote['at_install'])}",
        f"40% on Completion: {format_currency(quote['on_completion'])}",
        "",
        "PROFIT VIEW",
        f"Gross Profit Before Overhead: {format_currency(quote['gross_profit_before_overhead'])}",
        f"Estimated Net After Overhead: {format_currency(quote['estimated_net_after_overhead'])}",
    ])

    if quote["minimum_applied"]:
        lines.extend([
            "",
            "NOTE:",
            "Minimum pricing was applied.",
            "On small jobs, estimated profit can appear higher than real take-home.",
        ])

    return "\n".join(lines)


# ---------------------------------
# COMMANDS
# ---------------------------------
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.message.reply_text(
        "Welcome to the Amara Coatings Bot.\n\n"
        "Let’s build your quote.\n\n"
        "First, what is the customer name?"
    )
    return CUSTOMER_NAME


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.message.reply_text(
        "Quote canceled.",
        reply_markup=ReplyKeyboardRemove(),
    )
    return ConversationHandler.END


# ---------------------------------
# CONVERSATION STEPS
# ---------------------------------
async def get_customer_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()

    if not text:
        await update.message.reply_text("Please enter the customer name.")
        return CUSTOMER_NAME

    context.user_data["customer_name"] = text
    await update.message.reply_text("What is the project address?")
    return PROJECT_ADDRESS


async def get_project_address(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()

    if not text:
        await update.message.reply_text("Please enter the project address.")
        return PROJECT_ADDRESS

    context.user_data["project_address"] = text

    keyboard = [
        ["Epoxy / Flake", "Metallic Epoxy"],
        ["Solid Color Epoxy", "Grind & Seal"],
        ["Resin Bound", "Rubber Bound"],
    ]

    await update.message.reply_text(
        "Choose the service type:",
        reply_markup=ReplyKeyboardMarkup(
            keyboard,
            resize_keyboard=True,
            one_time_keyboard=True,
        ),
    )
    return SERVICE_TYPE


async def get_service_type(update: Update, context: ContextTypes.DEFAULT_TYPE):
    service_type = update.message.text.strip()

    if service_type not in SERVICES:
        await update.message.reply_text("Please choose a valid service type from the buttons.")
        return SERVICE_TYPE

    context.user_data["service_type"] = service_type
    service = SERVICES[service_type]

    await update.message.reply_text(
        f"Selected: {service_type}\n"
        f"Recommended rate range: {format_currency(service['min_rate'])} - {format_currency(service['max_rate'])} per sqft\n\n"
        f"What is the total square footage?",
        reply_markup=ReplyKeyboardRemove(),
    )
    return SQFT


async def get_sqft(update: Update, context: ContextTypes.DEFAULT_TYPE):
    value = clean_number(update.message.text)

    if value is None:
        await update.message.reply_text("Please enter square footage as a number. Example: 550")
        return SQFT

    if value <= 0:
        await update.message.reply_text("Square footage must be greater than 0.")
        return SQFT

    context.user_data["sqft"] = value

    service_type = context.user_data["service_type"]
    service = SERVICES[service_type]

    await update.message.reply_text(
        f"Enter the rate per sqft for {service_type}.\n"
        f"Recommended range: {format_currency(service['min_rate'])} - {format_currency(service['max_rate'])}\n\n"
        f"Examples: 5.5 or $5.50"
    )
    return RATE


async def get_rate(update: Update, context: ContextTypes.DEFAULT_TYPE):
    value = clean_number(update.message.text)

    if value is None:
        await update.message.reply_text("Please enter the rate as a number. Example: 5.5")
        return RATE

    if value <= 0:
        await update.message.reply_text("Rate must be greater than 0.")
        return RATE

    rate = value
    context.user_data["rate"] = rate

    service_type = context.user_data["service_type"]
    service = SERVICES[service_type]

    if rate < service["min_rate"] or rate > service["max_rate"]:
        await update.message.reply_text(
            f"Warning: {format_currency(rate)} is outside the recommended range for {service_type} "
            f"({format_currency(service['min_rate'])} - {format_currency(service['max_rate'])}).\n\n"
            f"That is okay if intentional."
        )

    await update.message.reply_text("Project notes? Type notes or type None:")
    return PROJECT_NOTES


async def get_project_notes(update: Update, context: ContextTypes.DEFAULT_TYPE):
    notes = update.message.text.strip()

    if not notes or notes.lower() == "none":
        notes = "None"

    context.user_data["project_notes"] = notes

    preview = build_quote_preview(context.user_data)

    keyboard = [["Confirm Quote", "Start Over"]]

    await update.message.reply_text(
        f"{preview}\n\nReview this quote.\nTap Confirm Quote to finish or Start Over to rebuild it.",
        reply_markup=ReplyKeyboardMarkup(
            keyboard,
            resize_keyboard=True,
            one_time_keyboard=True,
        ),
    )
    return CONFIRM_QUOTE


async def confirm_quote(update: Update, context: ContextTypes.DEFAULT_TYPE):
    choice = update.message.text.strip()

    if choice == "Start Over":
        context.user_data.clear()
        await update.message.reply_text(
            "Starting over.\n\nWhat is the customer name?",
            reply_markup=ReplyKeyboardRemove(),
        )
        return CUSTOMER_NAME

    if choice != "Confirm Quote":
        await update.message.reply_text("Please tap Confirm Quote or Start Over.")
        return CONFIRM_QUOTE

    final_quote = build_quote_preview(context.user_data)

    await update.message.reply_text(
        f"{final_quote}\n\nType /start to create another Amara Coatings quote.",
        reply_markup=ReplyKeyboardRemove(),
    )

    context.user_data.clear()
    return ConversationHandler.END


# ---------------------------------
# ERROR HANDLER
# ---------------------------------
async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE):
    logger.error("Exception while handling update:", exc_info=context.error)


# ---------------------------------
# MAIN
# ---------------------------------
def main():
    if BOT_TOKEN == "PASTE_YOUR_NEW_BOT_TOKEN_HERE":
        raise ValueError("Paste your real Telegram bot token into BOT_TOKEN before running the bot.")

    app = ApplicationBuilder().token(BOT_TOKEN).build()

    conv_handler = ConversationHandler(
        entry_points=[CommandHandler("start", start)],
        states={
            CUSTOMER_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_customer_name)],
            PROJECT_ADDRESS: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_project_address)],
            SERVICE_TYPE: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_service_type)],
            SQFT: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_sqft)],
            RATE: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_rate)],
            PROJECT_NOTES: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_project_notes)],
            CONFIRM_QUOTE: [MessageHandler(filters.TEXT & ~filters.COMMAND, confirm_quote)],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
        allow_reentry=True,
    )

    app.add_handler(conv_handler)
    app.add_error_handler(error_handler)

    print("Amara Coatings Bot is running...")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()