"""Validate an approved purchasing record on stdin. Persist only with --apply."""
import argparse
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP
import sys
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import GoodsReceipt, PurchaseOrder

Money = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]
Code = Annotated[str, Field(min_length=1, max_length=64)]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, hide_input_in_errors=True)


class Item(Record):
    sku: Code
    quantity: Decimal = Field(gt=0, max_digits=15, decimal_places=4)


class OrderItem(Item):
    unit_price: Decimal = Field(ge=0, max_digits=14, decimal_places=4)
    description: str = Field(default="", max_length=255)


class Receipt(Record):
    receipt_number: Code
    warehouse_location: str = Field(min_length=1, max_length=80)
    received_items: list[Item] = Field(min_length=1)


class Order(Record):
    po_number: Code
    supplier_name: str = Field(min_length=1, max_length=160)
    supplier_tax_id: str = Field(min_length=3, max_length=32)
    currency: str = Field(pattern="^[A-Z]{3}$")
    expected_items: list[OrderItem] = Field(min_length=1)
    subtotal_amount: Money
    tax_amount: Money
    total_amount: Money
    auto_approve_limit: Money = Decimal(0)
    receipts: list[Receipt] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_order(self) -> Self:
        quantities = {item.sku: item.quantity for item in self.expected_items}
        if len(quantities) != len(self.expected_items):
            raise ValueError("Use one order line per SKU")
        subtotal = sum((item.quantity * item.unit_price).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                       for item in self.expected_items)
        if subtotal <= 0 or subtotal != self.subtotal_amount or subtotal + self.tax_amount != self.total_amount:
            raise ValueError("Order lines, subtotal, tax and total must agree")
        received = defaultdict(Decimal)
        numbers = set()
        for receipt in self.receipts:
            receipt.receipt_number = receipt.receipt_number.upper()
            if len(receipt.receipt_number) > 64 or receipt.receipt_number in numbers:
                raise ValueError("Use a unique receipt number of up to 64 characters")
            numbers.add(receipt.receipt_number)
            for item in receipt.received_items:
                received[item.sku] += item.quantity
                if received[item.sku] > quantities.get(item.sku, 0):
                    raise ValueError("Received quantity exceeds the order or references an unknown SKU")
        return self


def insert_order(db: Session, order: Order) -> None:
    data = order.model_dump(exclude={"expected_items", "receipts"})
    po = PurchaseOrder(**data, expected_items=[item.model_dump(mode="json") for item in order.expected_items])
    po.receipts = [GoodsReceipt(**receipt.model_dump(mode="json")) for receipt in order.receipts]
    db.add(po)
    db.flush()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="insert one order and its receipts atomically")
    args = parser.parse_args()
    try:
        order = Order.model_validate_json(sys.stdin.buffer.read().removeprefix(b"\xef\xbb\xbf"))
    except ValidationError as exc:
        parser.error(str(exc))
    if not args.apply:
        print("Valid order. No records written.")
        return
    try:
        with SessionLocal.begin() as db:
            insert_order(db, order)
    except IntegrityError:
        parser.error("Order or receipt conflicts with existing records. No changes were made.")
    print(f"Imported one purchase order and {len(order.receipts)} receipt(s).")


if __name__ == "__main__":
    main()
