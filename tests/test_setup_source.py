"""The Windows installer is compiled only for a release, so this reads its source."""
import re
from pathlib import Path


def test_window_does_not_use_a_word_that_means_something_else_in_a_window():
    # Every window has a Name, Text, Menu and so on of its own. They win over constants of the class around it, without a warning.
    source = (Path(__file__).parent.parent / "packaging/windows/Setup.cs").read_text(encoding="utf8")
    constants = set(re.findall(r"const string (.*?);", source)) and {n for line in re.findall(r"const string (.*?);", source) for n in re.findall(r"(\w+) = ", line)}
    constants |= set(re.findall(r"static readonly string (\w+)", source))
    assert len(constants) > 4
    assert not constants & {"Name", "Text", "Tag", "Icon", "Menu", "Owner", "Site", "Parent", "ProductName", "ProductVersion", "CompanyName"}


def test_shortcuts_and_open_it_start_the_signed_python():
    # Smart App Control may block our own unsigned WholePaper.exe, but not the Python that is signed by its makers.
    folder = Path(__file__).parent.parent / "packaging/windows"
    source, launcher = ((folder / n).read_text(encoding="utf8") for n in ("Setup.cs", "Launcher.cs"))
    arguments = re.search(r'const string .*?Arguments = "([^"]+)"', source)
    assert arguments and f'"{arguments[1]}"' in launcher                  # both start the program the same way
    assert source.count("Shortcut(") == 3 and not re.search(r"Shortcut\((StartEntry|Desk), exe", source)
    assert re.search(r"link\.SetPath\(Python\(folder\)\)", source) and re.search(r"Process\.Start\(new ProcessStartInfo\(Python\(", source)


def test_release_test_reads_shortcuts_with_every_letter():
    # The scripting object for shortcuts loses letters that the computer's old code page lacks, so a right shortcut looks wrong.
    script = (Path(__file__).parent.parent / "packaging/windows/test_setup.ps1").read_text(encoding="utf8")
    assert "WScript.Shell" not in script and ".GetLink" in script
