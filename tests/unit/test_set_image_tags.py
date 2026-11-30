"""`make deploy` sets every image in use to the new tag and stops if one did not take."""

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/set_image_tags.sh"
REPO = "381232271655.dkr.ecr.us-east-1.amazonaws.com/headway"


def tfvars(tmp_path: Path, *names: str) -> Path:
    f = tmp_path / "terraform.tfvars"
    f.write_text(
        "".join(f'{n}_image_uri = "{REPO}-{n}:old"\n' for n in names) + "enable_r2 = true\n"
    )
    return f


def run(f: Path, r3: str, r4: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(SCRIPT), str(f), "abc1234", r3, r4], capture_output=True, text=True, check=False
    )


def test_sets_curate_and_transform_only_when_both_switches_are_off(tmp_path: Path) -> None:
    f = tfvars(tmp_path, "curate", "transform")
    assert run(f, "false", "false").returncode == 0
    text = f.read_text()
    assert f'"{REPO}-curate:abc1234"' in text and f'"{REPO}-transform:abc1234"' in text
    assert "enable_r2 = true" in text


def test_sets_the_train_and_api_tags_when_their_switches_are_on(tmp_path: Path) -> None:
    f = tfvars(tmp_path, "curate", "transform", "train", "api")
    assert run(f, "true", "true").returncode == 0
    text = f.read_text()
    assert ":old" not in text and text.count(":abc1234") == 4


def test_fails_naming_api_when_r4_is_on_and_its_tag_is_in_another_repository(
    tmp_path: Path,
) -> None:
    f = tfvars(tmp_path, "curate", "transform", "train")
    f.write_text(f.read_text() + f'api_image_uri = "{REPO}-train:old"\n')
    p = run(f, "true", "true")
    assert p.returncode == 1 and p.stderr.strip().endswith("api")


def test_a_switch_that_is_off_does_not_need_its_line(tmp_path: Path) -> None:
    f = tfvars(tmp_path, "curate", "transform")
    assert run(f, "false", "false").returncode == 0


def test_make_deploy_calls_the_script_with_the_switches() -> None:
    text = (ROOT / "Makefile").read_text()
    assert "scripts/set_image_tags.sh $(TFVARS) $(IMAGE_TAG)" in text
    assert "$(filter true,$(ENABLE_R3))" in text and "$(filter true,$(ENABLE_R4))" in text


def test_a_newly_enabled_train_image_gets_its_line_in_the_same_registry(tmp_path: Path) -> None:
    f = tfvars(tmp_path, "curate", "transform")  # R3 was off: there is no train_image_uri yet
    p = run(f, "true", "false")
    assert p.returncode == 0 and "added train_image_uri" in p.stderr
    text = f.read_text()
    assert f'train_image_uri = "{REPO}-train:abc1234"' in text
    assert text.count("train_image_uri") == 1 and "api_image_uri" not in text  # R4 stays off


def test_a_newly_enabled_api_image_gets_its_line_too(tmp_path: Path) -> None:
    f = tfvars(tmp_path, "curate", "transform", "train")
    p = run(f, "true", "true")
    assert p.returncode == 0
    assert f'api_image_uri = "{REPO}-api:abc1234"' in f.read_text()
    assert f.read_text().count(":abc1234") == 4  # curate, transform, train, api


def test_both_new_images_at_once_and_a_file_without_a_final_newline(tmp_path: Path) -> None:
    f = tfvars(tmp_path, "curate", "transform")
    f.write_text(f.read_text().rstrip("\n"))  # the last line has no newline
    assert run(f, "true", "true").returncode == 0
    lines = f.read_text().splitlines()
    assert f'train_image_uri = "{REPO}-train:abc1234"' in lines
    assert f'api_image_uri = "{REPO}-api:abc1234"' in lines
    assert "enable_r2 = true" in lines  # the last existing line was not glued to the new one


def test_the_registry_can_be_given_when_the_file_has_no_image_line_at_all(tmp_path: Path) -> None:
    f = tmp_path / "terraform.tfvars"
    f.write_text("enable_r2 = true\n")
    registry = "381232271655.dkr.ecr.us-east-1.amazonaws.com"
    p = subprocess.run(
        [str(SCRIPT), str(f), "abc1234", "false", "false", registry],
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    assert p.returncode == 0
    assert f'curate_image_uri = "{registry}/headway-curate:abc1234"' in f.read_text()


def test_with_no_line_and_no_registry_it_still_fails_naming_the_images(tmp_path: Path) -> None:
    f = tmp_path / "terraform.tfvars"
    f.write_text("enable_r2 = true\n")
    p = run(f, "false", "false")
    assert p.returncode == 1 and "curate transform" in p.stderr


def test_a_line_that_is_off_is_not_added(tmp_path: Path) -> None:
    f = tfvars(tmp_path, "curate", "transform")
    assert run(f, "false", "false").returncode == 0
    assert "train_image_uri" not in f.read_text() and "api_image_uri" not in f.read_text()
