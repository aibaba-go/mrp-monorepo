import { ApiError, type MessageKey } from "@mrp/api-client";

import { createUseT, type Catalog } from "../i18n/catalog";

/** A text for every reason that an answer can give (AC-COM-29): without one, this file does not
 * compile. Say what happened and, where it helps, what to do. */
export const errorCatalog: Catalog<MessageKey> = {
  en: {
    "error.administrator_exists":
      "This company already has an administrator, who can invite further people.",
    "error.administrator_role": "The administrator role always has every permission.",
    "error.already_invited":
      "This email address already has an open invitation. Create a new link for it in the list.",
    "error.already_member": "This person is already a member of this company.",
    "error.barcode_check_digit":
      "The last digit of this barcode does not fit the others. Check the number.",
    "error.barcode_taken": "{item} has this barcode already.",
    "error.bom_loop": "A product cannot contain itself: {path}.",
    "error.bom_replaced": "The parts of {record} are replaced.",
    "error.cell_required": "This is needed.",
    "error.choose_quantity": "Choose one quantity of each product.",
    "error.columns_missing": "Say which columns have what is needed.",
    "error.company_required": "No company is chosen. Open the start page and choose one.",
    "error.conflict": "Somebody else changed this at the same moment. Try again.",
    "error.contradiction": "Another row of the same BOM says “{value}”.",
    "error.conversion_in_use":
      "A unit that you have removed is still in use, for example in a BOM.",
    "error.conversion_twice": "Each unit can only be there once.",
    "error.cross_site": "This request did not come from a page of this system.",
    "error.currency_in_use":
      "The currency cannot change: there are purchase terms with prices in it.",
    "error.day_missing": "Say when the goods are expected: for the order, or for each line.",
    "error.email_unavailable": "This system cannot send email at the moment.",
    "error.file_empty": "There is nothing in this file below the titles.",
    "error.file_too_large":
      "This file is too large. Split it, or remove pictures and other sheets.",
    "error.file_unreadable":
      "This is not an Excel file (.xlsx) or CSV file. Save it as one of them.",
    "error.forbidden": "Your role does not allow this.",
    "error.http": "The server did not accept this request.",
    "error.in_future": "This is in the future.",
    "error.in_past": "This is over already.",
    "error.in_use": "This is still in use: {users}.",
    "error.in_use_by_deleted":
      "Deleted items still have this, and could not be restored without it: {users}.",
    "error.insufficient_stock": "Only {left} are left in this lot.",
    "error.internal": "Something went wrong on the server.",
    "error.invalid_credentials": "These sign-in details are not correct. Check both fields.",
    "error.item_is_draft": "This item is a draft. Activate it first.",
    "error.item_is_made": "This item is made, not bought.",
    "error.after_due": "This is after the day when it is due.",
    "error.item_is_bought": "This item is bought, not made.",
    "error.nothing_to_use": "None of the parts that are booked is in stock yet.",
    "error.part_used": "Some of this part has been used already.",
    "error.already_replaced": "There is a replacement order already: {name}.",
    "error.cannot_close": "Not received by the customer yet, or not dealt with: {names}",
    "error.not_all_shipped": "Not everything of this order has been shipped yet.",
    "error.not_shipped": "Nothing of this order has been shipped yet.",
    "error.order_closed": "The order is closed. Open it again first.",
    "error.already_shipped": "Something of this order has been shipped already.",
    "error.before_shipped": "This is before the day when it was shipped.",
    "error.goods_not_there": "Not in stock, or not booked for this order any more: {names}",
    "error.line_shipped": "What has been shipped has to stay in the order.",
    "error.more_than_booked": "At most {most} can be shipped: {name}",
    "error.shipment_delivered": "The customer has signed for it. Remove that first.",
    "error.item_not_draft": "An active item cannot become a draft again.",
    "error.item_not_sellable": "This item is not for sale.",
    "error.item_not_stocked": "This item is not kept in stock.",
    "error.items_are_drafts": "These items are still drafts: {names}. Activate them first.",
    "error.last_administrator": "A company needs at least one active administrator.",
    "error.line_received": "What was received cannot be changed here. Undo its receipt first.",
    "error.line_twice": "The same is in line {line} already.",
    "error.link_invalid": "This link is not valid: it was used, replaced, withdrawn or is too old.",
    "error.location_missing": "There is no location for goods. Add one first.",
    "error.lot_in_use":
      "Something was taken out of this lot already, or it is a part of another one. Count the stock, or write goods off.",
    "error.method_not_allowed": "The server did not accept this request.",
    "error.more_rights_than_own": "You cannot give or change permissions that you do not have.",
    "error.more_than_ordered": "Only {open} more are needed for this line.",
    "error.name_taken": "This name is already in use.",
    "error.network": "Cannot reach the server. Check your internet connection.",
    "error.not_a_number": "This is not a number, or has too many decimals.",
    "error.not_a_picture": "Choose a PNG or JPG picture of at most 2 MB.",
    "error.not_applicable":
      "This does not apply: the item is purchased, or it is not kept in stock.",
    "error.not_free": "Only {free} of this lot are free. The rest is booked for orders.",
    "error.not_found": "This does not exist, or it was deleted.",
    "error.not_signed_in": "Your session has ended. Sign in again.",
    "error.not_there": "There is nothing called “{value}”.",
    "error.number_taken": "This number is already in use, perhaps by a deleted record.",
    "error.number_used":
      "Numbers up to here may have been used already. Choose a higher one, or another prefix.",
    "error.one_default": "Of each kind of address only one can be the default.",
    "error.ordered_meanwhile":
      "Somebody else has put these into purchase orders meanwhile: {names}. Look at the list again.",
    "error.other_account": "This invitation is for another account.",
    "error.other_product": "This BOM is for another product.",
    "error.other_unit":
      "{item} was counted in {unit} then, and has another unit now. Enter the parts by hand.",
    "error.own_role": "You cannot change your own role.",
    "error.partly_received": "Something of this order was received already.",
    "error.password.common": "Too many people use this password. Choose another one.",
    "error.password.length": "A password has {minimum} to {maximum} characters.",
    "error.password.same_as_name": "The password must differ from your email and company name.",
    "error.pdf_unavailable":
      "PDF files cannot be made here. This computer has not the software for it.",
    "error.prices_missing": "Something has no price yet, or there is nothing to offer.",
    "error.quantity_twice": "Each quantity can only be there once.",
    "error.quotation_not_accepted": "The customer has not accepted quotation {name}.",
    "error.rate_missing": "Enter the exchange rate.",
    "error.reason_required": "Say why.",
    "error.record_deleted": "Somebody has deleted this meanwhile.",
    "error.requirements_changed": "The list has changed meanwhile. Look at it again.",
    "error.role_in_use":
      "Members or open invitations still use this role. Give them another role first.",
    "error.same_location": "The goods are there already.",
    "error.same_name": "There is already {record}. It will be added once more.",
    "error.several": "There are several of “{value}”. Use the number.",
    "error.sign_in_first": "Sign in to your account first.",
    "error.stock_is_booked":
      "{booked} of what is not there are booked for orders: {orders}. Release them first, or let the orders wait.",
    "error.stock_changed":
      "The stock has changed meanwhile: now {on_hand} are there. Check your count.",
    "error.submission_required": "This page is out of date. Reload it, then try again.",
    "error.submission_reused": "This was already sent with other content. Reload the page.",
    "error.tax_id_check_digit":
      "This is no Thai tax ID: it has 13 digits, and the last one must fit the others.",
    "error.too_long": "This is too long. At most {most} characters.",
    "error.too_many": "There can be {most} at most.",
    "error.too_many_attempts": "Too many failed attempts. Try again in 15 minutes.",
    "error.too_many_columns": "This file has more than {most} columns.",
    "error.too_many_rows": "This file has more than {most} rows. Split it into several files.",
    "error.too_small": "Some quantity would be 0. Choose a larger factor.",
    "error.unavailable": "The system is not available right now. Try again in a moment.",
    "error.unit_in_use":
      "The unit cannot change: purchase terms or other records already count in it.",
    "error.unknown_choice": "This is none of the possible values.",
    "error.unknown_unit": "A unit does not belong to its item any more. Choose it again.",
    "error.uses_deleted": "Something in it was deleted: {names}. Restore that first.",
    "error.validation": "Check this value.",
    "error.version_conflict": "Somebody else changed this meanwhile. Reload the page to see it.",
    "error.version_required": "This page is out of date. Reload it, then try again.",
    "error.visit_link_invalid":
      "This link has been used already or is too old. Enter the company again from the platform administration.",
    "error.wrong_password": "This is not your current password.",
    "error.wrong_status":
      "This is not possible any more, or not yet. Reload the page to see the present state.",
  },
  th: {},
  zh: {},
};

const useErrorT = createUseT(errorCatalog);

/** Turns whatever was thrown into a sentence for the person. */
export function useErrorText(): (error: unknown) => string {
  const t = useErrorT();
  return (error) =>
    error instanceof ApiError && error.messageKey in errorCatalog.en
      ? t(error.messageKey, error.details)
      : t("error.internal");
}

/** The same texts for reasons that are part of an answer, not the answer itself. */
export function useErrorReasons() {
  const t = useErrorT();
  return {
    text: (key: string, details?: Record<string, string | number>) =>
      key in errorCatalog.en ? t(key as MessageKey, details) : t("error.internal"),
    /** All of them, still with {names} where details belong. */
    templates: () =>
      Object.fromEntries(Object.keys(errorCatalog.en).map((key) => [key, t(key as MessageKey)])),
  };
}
