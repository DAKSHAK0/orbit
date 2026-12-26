"""Copy only runtime source into disposable test and model trial directories."""
from pathlib import Path
from shutil import copyfile


def copy_server(folder):
    for name in ('server.py','orbit_store.py'):
        copyfile(Path(__file__).with_name(name),Path(folder)/name)
