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
    "error.choose_quantity": "Choose one quantity of each product.",
    "error.company_required": "No company is chosen. Open the start page and choose one.",
    "error.conflict": "Somebody else changed this at the same moment. Try again.",
    "error.conversion_in_use":
      "A unit that you have removed is still in use, for example in a BOM.",
    "error.conversion_twice": "Each unit can only be there once.",
    "error.cross_site": "This request did not come from a page of this system.",
    "error.currency_in_use":
      "The currency cannot change: there are purchase terms with prices in it.",
    "error.email_unavailable": "This system cannot send email at the moment.",
    "error.forbidden": "Your role does not allow this.",
    "error.http": "The server did not accept this request.",
    "error.in_future": "This is in the future.",
    "error.in_past": "This is over already.",
    "error.in_use": "This is still in use: {users}.",
    "error.in_use_by_deleted":
      "Deleted items still have this, and could not be restored without it: {users}.",
    "error.internal": "Something went wrong on the server.",
    "error.invalid_credentials": "These sign-in details are not correct. Check both fields.",
    "error.item_not_draft": "An active item cannot become a draft again.",
    "error.last_administrator": "A company needs at least one active administrator.",
    "error.link_invalid": "This link is not valid: it was used, replaced, withdrawn or is too old.",
    "error.method_not_allowed": "The server did not accept this request.",
    "error.more_rights_than_own": "You cannot give or change permissions that you do not have.",
    "error.name_taken": "This name is already in use.",
    "error.network": "Cannot reach the server. Check your internet connection.",
    "error.not_a_picture": "Choose a PNG or JPG picture of at most 2 MB.",
    "error.not_applicable":
      "This does not apply: the item is purchased, or it is not kept in stock.",
    "error.not_found": "This does not exist, or it was deleted.",
    "error.not_signed_in": "Your session has ended. Sign in again.",
    "error.number_taken": "This number is already in use, perhaps by a deleted record.",
    "error.number_used":
      "Numbers up to here may have been used already. Choose a higher one, or another prefix.",
    "error.one_default": "Of each kind of address only one can be the default.",
    "error.other_account": "This invitation is for another account.",
    "error.other_unit":
      "{item} was counted in {unit} then, and has another unit now. Enter the parts by hand.",
    "error.own_role": "You cannot change your own role.",
    "error.password.common": "Too many people use this password. Choose another one.",
    "error.password.length": "A password has {minimum} to {maximum} characters.",
    "error.password.same_as_name": "The password must differ from your email and company name.",
    "error.pdf_unavailable": "PDF files cannot be made here. This computer has not the software for it.",
    "error.prices_missing": "Something has no price yet, or there is nothing to offer.",
    "error.quantity_twice": "Each quantity can only be there once.",
    "error.reason_required": "Say why.",
    "error.record_deleted": "Somebody has deleted this meanwhile.",
    "error.role_in_use":
      "Members or open invitations still use this role. Give them another role first.",
    "error.sign_in_first": "Sign in to your account first.",
    "error.submission_required": "This page is out of date. Reload it, then try again.",
    "error.submission_reused": "This was already sent with other content. Reload the page.",
    "error.tax_id_check_digit":
      "This is no Thai tax ID: it has 13 digits, and the last one must fit the others.",
    "error.too_small": "Some quantity would be 0. Choose a larger factor.",
    "error.too_many": "There can be {most} at most.",
    "error.too_many_attempts": "Too many failed attempts. Try again in 15 minutes.",
    "error.unavailable": "The system is not available right now. Try again in a moment.",
    "error.unit_in_use":
      "The unit cannot change: purchase terms or other records already count in it.",
    "error.unknown_unit": "A unit does not belong to its item any more. Choose it again.",
    "error.uses_deleted": "Something in it was deleted: {names}. Restore that first.",
    "error.validation": "Check this value.",
    "error.version_conflict": "Somebody else changed this meanwhile. Reload the page to see it.",
    "error.version_required": "This page is out of date. Reload it, then try again.",
    "error.visit_link_invalid":
      "This link has been used already or is too old. Enter the company again from the platform administration.",
    "error.wrong_status": "This is not possible any more, or not yet. Reload the page to see the present state.",
    "error.wrong_password": "This is not your current password.",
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
