"""團隊交換欄位與驗證規則（HackMD v0.1 及既有交換檔）。"""

import re
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator, AwareDatetime, BaseModel, BeforeValidator, ConfigDict,
    Field, HttpUrl, StrictInt, TypeAdapter, model_validator,
)


def nonempty(value: str) -> str:
    if value.strip().casefold() in {"", "-", "none", "nan", "不詳"}:
        raise ValueError("清洗資料不可使用缺值代碼")
    return value


def iso_date(value):
    if type(value) is date or isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        return value
    raise ValueError("日期須為 YYYY-MM-DD")


def iso_time(value):
    if isinstance(value, datetime) or isinstance(value, str) and re.match(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T", value):
        return value
    raise ValueError("擷取時間須為含時區的 ISO 8601 日期時間")


_url = TypeAdapter(HttpUrl)


def valid_url(value: str) -> str:
    _url.validate_python(value)
    return value


TAX_ID_PATTERN = r"^[0-9]{8}$"
TaxId = Annotated[str, Field(pattern=TAX_ID_PATTERN, examples=["07618057"])]
StockCode = Annotated[str, Field(pattern=r"^[0-9]{4}$")]
Text = Annotated[str, AfterValidator(nonempty)]
URL = Annotated[Text, AfterValidator(valid_url)]
Date = Annotated[date, BeforeValidator(iso_date)]
Month = Annotated[str, Field(pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$")]
Timestamp = Annotated[AwareDatetime, BeforeValidator(iso_time)]
Flags = Annotated[Text, Field(pattern=r"^[a-z][a-z0-9_]*(;[a-z][a-z0-9_]*)*$")]
Capital = Annotated[StrictInt, Field(ge=0)]
# CSV 路由既有回應以字串表示金額與百分比，保留原精度與表示法。
Amount = StrictInt | Annotated[str, Field(pattern=r"^-?[0-9]+$")]
Percent = Annotated[str, Field(pattern=r"^[+-]?([0-9]+(\.[0-9]*)?|\.[0-9]+)([eE][+-]?[0-9]+)?$")] | Annotated[float, Field(strict=True, allow_inf_nan=False)]


class SourceMetadata(BaseModel):
    source_name: Text
    source_url: URL
    source_file: Text | None = None
    source_record_id: Text | None = None
    source_as_of: Date | None = None
    source_period: Month | None = None
    retrieved_at: Timestamp
    quality_flags: Flags | None = None


class Company(SourceMetadata):
    company_tax_id: TaxId
    company_name: Text
    company_status: Text
    capital_stock_twd: Capital
    paid_in_capital_twd: Capital
    responsible_name: Text
    company_address_raw: Text
    company_address_clean: Text
    company_setup_date_raw: Text
    company_setup_date: Date
    company_change_date_raw: str | None = None
    company_change_date: Date | None = None
    register_authority: Text | None = None


class CompanyIdentity(BaseModel):
    """ETL 只使用共同名單中已核實的識別資料。"""

    company_tax_id: TaxId
    stock_code: StockCode


class CompanyMaster(CompanyIdentity):
    company_name: Text
    company_short_name: Text
    market: Literal["TWSE", "TPEX"]
    research_category: Literal["equipment", "component", "service"]
    selection_reason: Text
    selection_source_url: URL

class CompanyMasterResponse(CompanyIdentity):
    """共同企業主檔 API 回傳模型。"""

    company_name: Text
    company_short_name: Text
    market: Literal["TWSE", "TPEX"]
    research_category: Literal["equipment", "component", "service"] | None = None
    selection_reason: Text | None = None
    selection_source_url: URL | None = None

class Factory(SourceMetadata):
    model_config = ConfigDict(extra="allow")
    company_tax_id: TaxId
    factory_operator_tax_id: TaxId
    factory_registration_id: Text
    factory_name: Text
    address_raw: Text
    address_clean: Text
    county_city: Text | None = None
    district: Text | None = None
    industry_raw: str | None = None
    products_raw: str | None = None
    registration_status: Text
    registration_date_raw: str | None = None
    registration_date: Date | None = None
    establishment_approval_date_raw: str | None = None
    establishment_approval_date: Date | None = None

    @model_validator(mode="after")
    def match_operator(self) -> Self:
        if self.factory_operator_tax_id != self.company_tax_id:
            raise ValueError("工廠登記主體與研究公司統編不符")
        return self


class MonthlyRevenue(SourceMetadata):
    model_config = ConfigDict(extra="allow")
    company_tax_id: TaxId
    stock_code: StockCode
    revenue_month: Month
    reporting_scope: Literal["consolidated", "individual", "unknown"]
    monthly_revenue_raw: Text
    source_revenue_unit: Literal["TWD", "TWD_THOUSAND", "UNKNOWN"]
    monthly_revenue_twd: Amount
    previous_month_revenue_twd: Amount | None = None
    previous_year_same_month_revenue_twd: Amount | None = None
    ytd_revenue_twd: Amount | None = None
    previous_year_ytd_revenue_twd: Amount | None = None
    mom_growth_pct: Percent | None = None
    yoy_growth_pct: Percent | None = None
    revenue_note: Text | None = None

    @model_validator(mode="after")
    def check_units_and_rates(self) -> Self:
        if self.source_revenue_unit == "UNKNOWN":
            raise ValueError("來源單位未確認，無法交付新台幣金額")
        for base, rate in ((self.previous_month_revenue_twd, self.mom_growth_pct),
                           (self.previous_year_same_month_revenue_twd, self.yoy_growth_pct)):
            if rate is not None and (base is None or Decimal(base) == 0):
                raise ValueError("比較期缺值或為零時，成長率應留空")
        return self
class Announcement(SourceMetadata):
    """重大訊息資料驗證模型。"""

    company_tax_id: TaxId
    stock_code: StockCode
    announcement_id: Text | None = None
    announcement_date: Date
    announcement_time: Text | None = None
    announcement_title: Text
    announcement_url: URL
    announcement_content: Text | None = None
    event_date: Date | None = None
    announcement_category: Text | None = None