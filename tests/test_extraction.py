"""Tests for regex bill extractor on clean and messy inputs."""
from __future__ import annotations

from datetime import date, time
from decimal import Decimal

from claimchecker.extract.extractor import extract_bill
from claimchecker.schemas import Category


def test_clean_meal_bill():
    text = (
        "Vendor: Spice Garden\n"
        "Category: meal\n"
        "Bill No: INV-2025-101\n"
        "Date: 2025-11-02\n"
        "Time: 13:30\n"
        "GSTIN: 29ABCDE1234F1Z5\n"
        "- Masala Dosa 180.00\n"
        "- Filter Coffee 70.00\n"
        "Total: Rs 250.00\n"
    )
    bill = extract_bill(text)
    assert bill.vendor == "Spice Garden"
    assert bill.bill_number == "INV-2025-101"
    assert bill.bill_date == date(2025, 11, 2)
    assert bill.bill_time == time(13, 30)
    assert bill.amount == Decimal("250.00")
    assert bill.category == Category.meal
    assert bill.gst_number == "29ABCDE1234F1Z5"
    assert bill.total_consistent is True
    assert bill.has_restricted_items is False


def test_messy_empty_and_unreadable_never_raises():
    empty = extract_bill("")
    assert empty.amount is None
    assert empty.total_consistent is False
    assert empty.extraction_notes

    unreadable = extract_bill("Vendor: Unknown Cafe\nDate: bad-date\nTotal: ???\n")
    assert unreadable.vendor == "Unknown Cafe"
    assert unreadable.bill_date is None
    assert unreadable.amount is None
    assert unreadable.total_consistent is False


def test_line_item_mismatch_flags_total_consistent_false():
    text = (
        "Vendor: Urban Tandoor\n"
        "Category: meal\n"
        "Bill No: INV-99\n"
        "Date: 2025-11-02\n"
        "GSTIN: 29ABCDE1234F1Z5\n"
        "- Paneer Tikka 200.00\n"
        "- Naan 100.00\n"
        "Total: Rs 500.00\n"
    )
    bill = extract_bill(text)
    assert bill.amount == Decimal("500.00")
    assert bill.total_consistent is False


def test_alcohol_and_airport_cab_detection():
    cab = extract_bill(
        "Vendor: Airport Express Cabs\n"
        "Bill No: CAB-12\n"
        "Date: 2025-11-03\n"
        "Pickup: 10:15\n"
        "Drop: Airport Terminal 2\n"
        "GSTIN: 29ABCDE1234F1Z5\n"
        "Total: Rs 780.00\n"
    )
    assert cab.category == Category.cab
    assert cab.airport_trip is True

    alcohol = extract_bill(
        "Vendor: Bistro Verde\n"
        "Bill No: MEAL-77\n"
        "Date: 2025-11-03\n"
        "GSTIN: 29ABCDE1234F1Z5\n"
        "- Craft Beer 350.00\n"
        "Total: Rs 350.00\n"
    )
    assert alcohol.has_restricted_items is True


def test_dinner_not_classified_as_hotel():
    bill = extract_bill(
        "Vendor: Annapoorna Restaurant\n"
        "Item: Dinner\n"
        "Total: Rs 500.00\n"
    )
    assert bill.category == Category.meal


def test_hotel_vendor_with_explicit_meal_category():
    bill = extract_bill(
        "Vendor: Hotel Annapoorna\n"
        "Category: Meals\n"
        "Item: Lunch\n"
        "Total: Rs 450.00\n"
    )
    assert bill.category == Category.meal


def test_plural_meals_category():
    bill = extract_bill(
        "Vendor: Annapoorna Restaurant\n"
        "Category: Meals\n"
        "Item: Dinner\n"
        "Total: Rs 500.00\n"
    )
    assert bill.category == Category.meal


def test_hotel_accommodation_category():
    bill = extract_bill(
        "Vendor: Grand Residency\n"
        "Nights: 2\n"
        "Room Charges: Rs 6000.00\n"
        "Total: Rs 6000.00\n"
    )
    assert bill.category == Category.hotel


def test_taxi_category():
    bill = extract_bill(
        "Vendor: Ola Taxi\n"
        "Pickup: 10:30\n"
        "Total: Rs 350.00\n"
    )
    assert bill.category == Category.cab


def test_train_category():
    bill = extract_bill(
        "Vendor: IRCTC\n"
        "Class: 3AC\n"
        "Total: Rs 1200.00\n"
    )
    assert bill.category == Category.train
