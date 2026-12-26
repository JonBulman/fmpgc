# Standard library
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import os
import sys

from fmpgc_package import (
    config_utils,
    email_utils,
    fmpgc_classes,
    get_menu_option,
    setup_environment,
)


def main():
    todays_date = datetime.now(tz=ZoneInfo("Europe/London"))
    print(f"\n--- SCRIPTS STARTING: {todays_date} ---\n")

    setup_environment()
    args = config_utils.parse_common_args(
        "FMPGC Membership Communication & Administration System"
    )

    print(f"Config file: [{args.config_file}]")
    print(f"Data folder: [{args.data_folder}]")
    print(f"CSV file: [{args.csv_file}]")

    config = config_utils.load_config(args.config_file)
    if config is None:
        print("No configuration file loaded - exiting")
        return 1

    settings = config_utils.AppSettings.from_config(config)
    print(f"BCC Emails: [{settings.bcc_emails}]")
    print(f"The current working directory is: [{os.getcwd()}]\n")

    try:
        csv_data = config_utils.load_members_csv(args.csv_file)
    except (OSError, ValueError) as e:
        print(f"Error loading CSV file: [{e}]")
        sys.exit(1)

    for index, row in csv_data.iterrows():
        print(f"CSV Loaded: [{index}] Name: [{row['Name']}] Email: [{row['Email']}]")

    column_names = csv_data.columns.tolist()
    print(
        f"\nThe following {len(column_names)} names may be used as variables "
        f"in the html templates\n{column_names}\n"
        f"e.g. {{{{Name}}}} will be replaced with that row/column contents\n"
    )

    try:
        templates = config_utils.load_templates(args.data_folder)
    except OSError as e:
        print(f"Error reading template file: [{e}]")
        sys.exit(1)

    print("------------- ")

    email_bcc = False
    bcc_input = input("Send Email as BCC to recipient? (non-blank is yes)? -> ")
    if bcc_input != "":
        email_bcc = True
        print(
            "Emails will be sent as BCC to the member, and the member will not "
            "see the email address of the sender"
        )

    message_log = config_utils.SystemMonitor()

    only_once_template = False
    tailored_subject = ""
    tailored_attachment = ""
    tailored_html = ""
    broadcast_template = fmpgc_classes.OPTION_DEFINITIONS[fmpgc_classes.Option.TAILORED_TEMPLATE][3]

    while True:
        option = get_menu_option()
        if option == fmpgc_classes.Option.EXIT:
            print("Goodbye")
            break

        default_subject = fmpgc_classes.OPTION_DEFINITIONS[option.value][2]
        default_template = fmpgc_classes.OPTION_DEFINITIONS[option.value][3]

        if option == fmpgc_classes.Option.TAILORED_TEMPLATE:
            if not only_once_template:
                tmpl_input = input(f"Enter template text (defaults to {default_template})-> ")
                if tmpl_input != "":
                    broadcast_template = tmpl_input

                if broadcast_template not in templates:
                    print(f"Loading template: {broadcast_template}")
                    try:
                        htmlfile = Path(args.data_folder) / Path(broadcast_template)
                        tailored_html = htmlfile.read_text(encoding="utf-8")
                    except OSError as e:
                        print(f"Error reading template file: [{e}]")
                        sys.exit(1)
                else:
                    tailored_html = templates[broadcast_template]

                entered_subject = input(f"Enter subject text (defaults to {default_subject})-> ")
                tailored_subject = entered_subject if entered_subject != "" else default_subject
                tailored_attachment = input("Enter Attachment (blank for none) -> ")
                only_once_template = True

            subject = tailored_subject
            template_html = tailored_html
            attachment = tailored_attachment
        else:
            subject = default_subject
            template_html = templates[default_template]
            attachment = ""

        email_utils.send_email_batch(
            df=csv_data,
            option=option,
            subject=subject,
            template_html=template_html,
            settings=settings,
            message_log=message_log,
            attachment=attachment,
            email_bcc=email_bcc,
        )


if __name__ == "__main__":
    main()