"""ChatDev's command, over SATE.C's engine. The arguments are upstream's."""
import argparse
import logging
import os
import sys

root = os.path.dirname(__file__)
sys.path.append(root)

from company.chain import Company, NotConverted      # noqa: E402
from company.engine import Run                       # noqa: E402
from company.guard import Watch, load               # noqa: E402
from company.model import MODELS                     # noqa: E402

FILES = ("ChatChainConfig.json", "PhaseConfig.json", "RoleConfig.json")


def get_config(company):
    """The three files of a config; one that it does not have is the default's."""
    own = [os.path.join(root, "CompanyConfig", company, name) for name in FILES]
    return tuple(path if os.path.exists(path) else os.path.join(root, "CompanyConfig", "Default", name) for path, name in zip(own, FILES))


parser = argparse.ArgumentParser(description='argparse')
parser.add_argument('--config', type=str, default="Default",
                    help="Name of config, which is used to load configuration under CompanyConfig/")
parser.add_argument('--org', type=str, default="DefaultOrganization",
                    help="Name of organization, your software will be generated in WareHouse/name_org_timestamp")
parser.add_argument('--task', type=str, default="Develop a basic Gomoku game.",
                    help="Prompt of software")
parser.add_argument('--name', type=str, default="Gomoku",
                    help="Name of software, your software will be generated in WareHouse/name_org_timestamp")
parser.add_argument('--model', type=str, default="GPT_3_5_TURBO",
                    help="GPT Model, choose from {'GPT_3_5_TURBO', 'GPT_4', 'GPT_4_TURBO', 'GPT_4O', 'GPT_4O_MINI'}")
parser.add_argument('--path', type=str, default="",
                    help="Your file directory, ChatDev will build upon your software in the Incremental mode")
args = parser.parse_args()

try:
    house = os.path.join(root, "WareHouse")
    os.makedirs(house, exist_ok=True)
    company = Company(get_config(args.config), args.task, args.name, args.org, MODELS[args.model], house,
                      Watch(load(os.environ.get("CHATDEV_GUARD"))))
except NotConverted as missing:
    sys.exit(f"{args.config}: {missing}")
logging.basicConfig(filename=company.log, level=logging.INFO, format='[%(asctime)s %(levelname)s] %(message)s',
                    datefmt='%Y-%d-%m %H:%M:%S', encoding="utf-8")
Run(company).go()
