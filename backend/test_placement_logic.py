"""Offline regression tests for placement extraction and retrieval helpers."""

import unittest

from pdf_processor import (
    COMPANY_COLUMN_HEADERS,
    COUNT_COLUMN_HEADERS,
    chunk_text,
    find_col_idx,
    parse_salary,
    parse_stipend,
)
from placement_rag import (
    RECORDS_COLLECTION,
    detect_intent,
    extract_company_from_question,
    extract_years_from_question,
    query_company_yearly,
    query_highest_package,
    query_lowest_package,
    query_total_placements_per_year,
)


class CapturingCollection:
    def __init__(self):
        self.pipeline = None

    def aggregate(self, pipeline):
        self.pipeline = pipeline
        return []


class CapturingDatabase:
    def __init__(self):
        self.collection = CapturingCollection()

    def __getitem__(self, name):
        if name != RECORDS_COLLECTION:
            raise KeyError(name)
        return self.collection


class PlacementLogicTests(unittest.TestCase):
    def test_chunking_rejects_a_non_advancing_window(self):
        with self.assertRaises(ValueError):
            chunk_text("sample", chunk_size=100, overlap=100)

    def test_chunking_preserves_overlap(self):
        chunks = chunk_text("abcdefghij", chunk_size=5, overlap=2)
        self.assertEqual(chunks, ["abcde", "defgh", "ghij"])

    def test_years_are_unique_and_sorted(self):
        self.assertEqual(extract_years_from_question("2026 vs 2024 and 2026"), [2024, 2026])

    def test_company_detection_does_not_match_a_larger_word(self):
        self.assertIsNone(extract_company_from_question("Is googler hiring?"))
        self.assertEqual(extract_company_from_question("Did Google visit?"), "Google")

    def test_company_query_escapes_regex_metacharacters(self):
        db = CapturingDatabase()
        query_company_yearly(db, "A.B", [2026])
        match = db.collection.pipeline[0]["$match"]
        self.assertEqual(match["company"]["$regex"], "A\\.B")
        self.assertEqual(match["year"], {"$in": [2026]})

    def test_count_column_ignores_serial_number_header(self):
        headers = ["S.No.", "Company Name", "Number Selected", "Salary"]
        self.assertEqual(find_col_idx(headers, COMPANY_COLUMN_HEADERS), 1)
        self.assertEqual(find_col_idx(headers, COUNT_COLUMN_HEADERS), 2)

    def test_salary_and_stipend_parse_comma_formatted_values(self):
        self.assertEqual(parse_salary("55,00,000.00"), 5_500_000)
        self.assertEqual(parse_stipend("Rs. 135000 (3 Months Internship)"), 135_000)

    def test_intent_detects_company_and_years_for_structured_query(self):
        intent = detect_intent("How many students placed in Google from 2021 to 2026?")
        self.assertEqual(intent["company_mentioned"], "Google")
        self.assertEqual(intent["years_mentioned"], [2021, 2026])

    def test_total_query_filters_selected_years(self):
        db = CapturingDatabase()
        query_total_placements_per_year(db, [2023, 2026])
        self.assertEqual(db.collection.pipeline[0]["$match"]["year"], {"$in": [2023, 2026]})

    def test_highest_package_sorts_before_grouping(self):
        db = CapturingDatabase()
        query_highest_package(db, 2026)
        self.assertEqual(db.collection.pipeline[1], {"$sort": {"salary": -1}})

    def test_lowest_package_sorts_before_grouping(self):
        db = CapturingDatabase()
        query_lowest_package(db, 2026)
        self.assertEqual(db.collection.pipeline[1], {"$sort": {"salary": 1}})


if __name__ == "__main__":
    unittest.main()
