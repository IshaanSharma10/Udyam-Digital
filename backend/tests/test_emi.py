from app.services.emi import MIN_SETUP_FOR_EMI, emi_options


def test_emi_options_below_minimum_only_offers_pay_upfront():
    quote = {"setup_total": MIN_SETUP_FOR_EMI - 1, "monthly_incl_gst": 1000}
    options = emi_options(quote)
    assert set(options.keys()) == {"1"}


def test_emi_options_at_minimum_offers_all_plans():
    quote = {"setup_total": MIN_SETUP_FOR_EMI, "monthly_incl_gst": 1000}
    options = emi_options(quote)
    assert set(options.keys()) == {"1", "3", "6"}


def test_emi_options_above_minimum_offers_all_plans():
    quote = {"setup_total": MIN_SETUP_FOR_EMI * 10, "monthly_incl_gst": 1000}
    options = emi_options(quote)
    assert set(options.keys()) == {"1", "3", "6"}


def test_emi_options_zero_setup_fee_only_offers_pay_upfront():
    quote = {"setup_total": 0, "monthly_incl_gst": 1000}
    options = emi_options(quote)
    assert set(options.keys()) == {"1"}
    assert options["1"]["installments_incl_gst"] == [0]
