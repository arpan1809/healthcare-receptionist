-- Available appointment slots, pre-generated per department
create table if not exists slots (
    id uuid primary key default gen_random_uuid(),
    department text not null,
    date date not null,
    time time not null,
    is_booked boolean not null default false,
    created_at timestamptz default now()
);

create table if not exists appointments (
    id uuid primary key default gen_random_uuid(),
    slot_id uuid references slots(id),
    patient_name text not null,
    date_of_birth text,
    reason text,
    department text not null,
    callback_number text,
    created_at timestamptz default now()
);

-- Call transcripts/state transitions for debugging + demo purposes
create table if not exists call_logs (
    id uuid primary key default gen_random_uuid(),
    call_sid text,
    transcript jsonb,
    final_state text,
    intent text,
    created_at timestamptz default now()
);

create index if not exists idx_slots_dept_date on slots(department, date, is_booked);
