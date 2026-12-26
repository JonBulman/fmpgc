import argparse
from dataclasses import dataclass
import json
import logging
import os
from pathlib import Path
import sys
import time

# Third-party
import pandas as pd
from dotenv import load_dotenv

from fmpgc_package import fmpgc_classes

if getattr(sys, "frozen", False):
    exe_path = Path(sys.executable).resolve()
    # Step out of fmpgc.app/Contents/MacOS/ to reach fmpgc_release/
    if sys.platform == "darwin" and exe_path.parts[-3:-1] == ("Contents", "MacOS"):
        APP_DIR = exe_path.parents[3]
    else:
        APP_DIR = exe_path.parent
else:
    APP_DIR = Path(__file__).resolve().parents[2]

DATA_DIR = APP_DIR / "data"
MEMBERS_CSV = DATA_DIR / "fmpgc_members.csv"
SETTINGS_JSON = DATA_DIR / "fmpgc_settings.json"
LOG_FILE = APP_DIR / "fmpgc_logs.jsonl"

REQUIRED_CSV_COLUMNS = {"Name", "Email", "Invite Link"}


@dataclass
class AppSettings:
    it_credentials: str
    it_token_file: str
    membership_credentials: str
    membership_token_file: str
    fmpgc_it_email: str
    fmpgc_membership_email: str
    bcc_emails: str

    @classmethod
    def from_config(cls, config: dict) -> "AppSettings":
        return cls(
            it_credentials=get_variable("GOOGLE_FMPGC_IT_CREDENTIALS", config),
            it_token_file=get_variable("GOOGLE_FMPGC_IT_TOKEN", config),
            membership_credentials=get_variable("GOOGLE_FMPGC_MEMBERSHIP_CREDENTIALS", config),
            membership_token_file=get_variable("GOOGLE_FMPGC_MEMBERSHIP_TOKEN", config),
            fmpgc_it_email=get_variable("FMPGC_IT_EMAIL", config),
            fmpgc_membership_email=get_variable("FMPGC_MEMBERSHIP_EMAIL", config),
            bcc_emails=get_variable("FMPGC_BCC_EMAILS", config),
        )


def setup_environment():
    load_dotenv()


def parse_common_args(description: str) -> argparse.Namespace:
    """Parse shared CLI arguments for both CLI and GUI entry points."""
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument(
        "--data-folder", "-d",
        type=str,
        default=str(DATA_DIR),
        help="Location of the data folder",
    )
    parser.add_argument(
        "--config-file", "-c",
        type=str,
        default=str(SETTINGS_JSON),
        help="Location of the config file",
    )
    parser.add_argument(
        "--csv-file", "-csv",
        type=str,
        default=str(MEMBERS_CSV),
        help="Location of the CSV file",
    )
    return parser.parse_args()


def load_config(configfile):
    if getattr(sys, "frozen", False):
        config_path = os.path.join(APP_DIR, configfile)
    else:
        config_path = os.path.join(os.getcwd(), configfile)

    config = None
    if os.path.isfile(config_path):
        with open(config_path, "r") as f:
            config = json.load(f)
        print(f"Config loaded: [{config_path}]")
    else:
        print(f"Failed to find config: [{config_path}]")

    return config


def get_variable(name, config=None):
    """
    Return a configuration value as a string.

    Order of precedence:
    1. Environment variable
    2. Configuration dictionary
    3. Empty string
    """
    return str(
        os.getenv(name)
        or (config.get(name) if config else "")
        or ""
    )


def load_members_csv(csv_path: str) -> pd.DataFrame:
    """Load and validate the members CSV file."""
    df = pd.read_csv(csv_path, encoding="cp1252")
    df = df.dropna(how="all")

    missing_columns = REQUIRED_CSV_COLUMNS - set(df.columns)
    if missing_columns:
        raise ValueError(
            f"CSV is missing required columns: {', '.join(sorted(missing_columns))}"
        )
    return df


def get_menu_option() -> fmpgc_classes.Option:
    while True:
        print("\nOptions:")
        print("-------------")

        for item in fmpgc_classes.OPTION_DEFINITIONS:
            option = item[1]
            description = item[0]
            print(f"{option.value}. {description}")

        print("-------------")
        user_input = input("Select option: ")

        try:
            i = int(user_input)
            return fmpgc_classes.Option(i)
        except ValueError:
            print(f"\n[!] Error: Please enter a valid number, not '{user_input}'.")
        except Exception as e:
            print(f"\n[!] Error: Not a valid menu option {e}.")


def load_templates(data_folder: str) -> dict[str, str]:
    templates = {}
    for items in fmpgc_classes.OPTION_DEFINITIONS:
        template_name = items[3]
        if template_name is not None:
            htmlfile = Path(data_folder) / template_name
            templates[template_name] = htmlfile.read_text(encoding="utf-8")
    return templates


def template_edit_html(row: pd.Series, inputhtml: str) -> str:
    """Replace {{ColumnName}} placeholders in the HTML template with row values."""
    body = inputhtml
    for col in row.index:
        value = row[col]
        replacement = "" if pd.isna(value) else str(value)
        body = body.replace(f"{{{{{col}}}}}", replacement)
    return body


class SystemMonitor:
    def messagelog(self, to: str, message: str, action: str, result: str) -> None:
        log_data = {
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "logger_name": logger.name,
            "level": "INFO",
            "to": to,
            "action": action,
            "result": result,
            "message": message,
        }
        print(f"Log: {to} | Action: {action} | Result: {result} | Message: {message}")
        logger.info(json.dumps(log_data))


logging.basicConfig(
    level=logging.INFO,
    format="%(message)s",
    handlers=[
        logging.FileHandler(LOG_FILE, mode="a"),
    ],
)

logger = logging.getLogger(__name__)