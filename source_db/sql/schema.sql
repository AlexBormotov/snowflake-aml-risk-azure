-- Core banking source tables. Columns and types mirror the generator's output; keys are the CDC net-change keys.
create table dbo.customers (
    customer_id bigint not null primary key,
    full_name nvarchar(200) not null,
    email nvarchar(200) not null,
    phone nvarchar(32) not null,
    date_of_birth date not null,
    address nvarchar(400) not null,
    segment nvarchar(16) not null
);
GO
create table dbo.accounts (
    account_id bigint not null primary key,
    customer_id bigint not null,
    iban nvarchar(34) not null,
    currency nvarchar(3) not null,
    opened_date date not null
);
GO
create table dbo.transactions (
    transaction_id bigint not null primary key,
    debit_account_id bigint not null,
    credit_account_id bigint not null,
    amount_minor bigint not null,
    currency nvarchar(3) not null,
    booking_date date not null,
    value_date date not null,
    channel nvarchar(16) not null,
    device_id nvarchar(32) not null
);
