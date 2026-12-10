from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from athlete_growth.adapters.files import importer

FIXTURES = Path(__file__).parents[1] / "fixtures"


class FileImporterTests(unittest.TestCase):
    def test_reads_csv_activity_with_typed_metrics(self) -> None:
        source_type = getattr(importer, "FileDataSource", None)
        self.assertIsNotNone(source_type)

        batch = source_type().read(FIXTURES / "activities.csv")

        self.assertEqual(len(batch.records), 1)
        record = batch.records[0]
        self.assertEqual(record.kind, "activity")
        self.assertEqual(record.payload["distance_m"], 5000.0)
        self.assertEqual(record.payload["avg_hr"], 145.0)

    def test_reads_tcx_activity(self) -> None:
        source_type = getattr(importer, "FileDataSource", None)
        self.assertIsNotNone(source_type)

        batch = source_type().read(FIXTURES / "activity.tcx")

        record = batch.records[0]
        self.assertEqual(record.payload["sport"], "running")
        self.assertEqual(record.payload["duration_min"], 30.0)
        self.assertEqual(record.payload["distance_m"], 5000.0)
        self.assertEqual(record.payload["lap_count"], 1)
        self.assertEqual(record.payload["laps"][0]["distance_m"], 5000.0)

    def test_tcx_import_preserves_every_recorded_lap(self) -> None:
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "long.tcx"
            path.write_text(
                "<TrainingCenterDatabase><Activities><Activity Sport='Running'>"
                "<Id>2026-10-24T23:00:00Z</Id>"
                + "<Lap><TotalTimeSeconds>300</TotalTimeSeconds>"
                "<DistanceMeters>1000</DistanceMeters></Lap>" * 205
                + "</Activity></Activities></TrainingCenterDatabase>",
                encoding="utf-8",
            )
            record = importer.FileDataSource().read(path).records[0]
            self.assertEqual(record.payload["lap_count"], 205)
            self.assertEqual(len(record.payload["laps"]), 205)

    def test_suunto_fit_provenance_can_be_selected(self) -> None:
        batch = importer.FileDataSource().read(FIXTURES / "activity.tcx", source="suunto")
        self.assertEqual(batch.records[0].source, "suunto")

    def test_apple_health_zip_imports_workout_weight_and_merged_sleep(self) -> None:
        xml = b"""<?xml version='1.0' encoding='UTF-8'?>
<HealthData>
  <Record type='HKCategoryTypeIdentifierSleepAnalysis'
    value='HKCategoryValueSleepAnalysisAsleepCore'
    startDate='2026-10-24 23:00:00 +0800' endDate='2026-10-25 01:00:00 +0800'/>
  <Record type='HKCategoryTypeIdentifierSleepAnalysis' value='HKCategoryValueSleepAnalysisAsleepREM'
    startDate='2026-10-25 00:30:00 +0800' endDate='2026-10-25 01:30:00 +0800'/>
  <Record type='HKQuantityTypeIdentifierBodyMass' value='70' unit='kg'
    uuid='weight-1' startDate='2026-10-25 08:00:00 +0800'/>
  <Workout workoutActivityType='HKWorkoutActivityTypeRunning' uuid='workout-1'
    startDate='2026-10-25 09:00:00 +0800' endDate='2026-10-25 09:30:00 +0800'
    duration='30' durationUnit='min' totalDistance='5' totalDistanceUnit='km'/>
</HealthData>"""
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "export.zip"
            with ZipFile(path, "w") as archive:
                archive.writestr("apple_health_export/export.xml", xml)
            batch = importer.FileDataSource().read(path)
        self.assertEqual(len(batch.records), 3)
        activity = next(record for record in batch.records if record.kind == "activity")
        sleep = next(record for record in batch.records if record.kind == "sleep")
        weight = next(record for record in batch.records if record.kind == "body-weight")
        self.assertEqual(activity.source, "apple-health")
        self.assertEqual(activity.payload["distance_m"], 5000)
        self.assertEqual(sleep.payload["sleep_seconds"], 9000)
        self.assertEqual(weight.payload["weight_kg"], 70)

    def test_non_apple_zip_is_rejected(self) -> None:
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "other.zip"
            with ZipFile(path, "w") as archive:
                archive.writestr("data.txt", "x")
            with self.assertRaisesRegex(ValueError, "Apple Health export.xml"):
                importer.FileDataSource().read(path)

    def test_apple_health_reads_modern_workout_statistics_distance(self) -> None:
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "export.xml"
            path.write_text("""<HealthData>
<Workout workoutActivityType='HKWorkoutActivityTypeCycling' uuid='bike-one'
 startDate='2026-10-25 09:00:00 +0800' endDate='2026-10-25 10:00:00 +0800'>
 <WorkoutStatistics type='HKQuantityTypeIdentifierDistanceCycling' sum='20' unit='km'/>
</Workout></HealthData>""", encoding="utf-8")
            record = importer.FileDataSource().read(path, source="apple-health").records[0]
        self.assertEqual(record.payload["distance_m"], 20000)


if __name__ == "__main__":
    unittest.main()
