from __future__ import annotations

import json
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from athlete_growth.interfaces.cli import main as cli


class DeviceFileImportTests(unittest.TestCase):
    def _run(self, arguments: list[str]) -> tuple[int, dict[str, object]]:
        output = StringIO()
        with redirect_stdout(output):
            code = cli.main(arguments)
        result = output.getvalue().strip()
        return code, json.loads(result) if result.startswith("{") else {}

    def test_apple_export_reimport_is_idempotent(self) -> None:
        with TemporaryDirectory() as temporary:
            home = Path(temporary) / "home"
            export = Path(temporary) / "apple.zip"
            with ZipFile(export, "w") as archive:
                archive.writestr("apple_health_export/export.xml", """
<HealthData>
<Workout workoutActivityType='HKWorkoutActivityTypeCycling' uuid='ride-one'
 startDate='2026-10-25 09:00:00 +0800' endDate='2026-10-25 10:00:00 +0800'
 duration='60' durationUnit='min' totalDistance='20' totalDistanceUnit='km'/>
</HealthData>""")
            code, _ = self._run([
                "init", "--name", "Synthetic", "--timezone", "Asia/Shanghai",
                "--data-home", str(home),
            ])
            self.assertEqual(code, 0)
            command = ["import-file", str(export), "--source", "apple-health",
                       "--data-home", str(home)]
            first_code, first = self._run(command)
            second_code, second = self._run(command)
            self.assertEqual((first_code, second_code), (0, 0))
            self.assertEqual(first["inserted"], 1)
            self.assertEqual(second["inserted"], 0)
            self.assertEqual(second["duplicates"], 1)


if __name__ == "__main__":
    unittest.main()
