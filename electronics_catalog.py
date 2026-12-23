"""Data-only UI catalog; calculators and numerical dependencies remain lazy."""


def entry(title, hint, *fields):
    return dict(title=title, hint=hint, fields=[dict(label=label, example=example) for label,example in fields])


CATALOG = {
    'led': entry('LED series resistor', 'Fixed LED forward drop. E12 rounds upward; tolerance and component ratings remain unchecked.',
                 ('Supply voltage','5 V'),('LED forward voltage','2 V'),('Target current','10 mA')),
    'resistor': entry('Resistor power and tolerance', 'Fixed applied DC voltage; thermal derating, pulse and voltage ratings are not verified.',
                      ('Applied voltage','5 V'),('Nominal resistance','330 ohm'),('Rated power','0.25 W'),('Resistance tolerance','5 %')),
    'bands': entry('Resistor color bands', 'Common four/five-band parts, supplied reading direction. Does not infer power rating or identify photographs.',
                   ('Colors in reading order','yellow violet red gold')),
    'loadeddivider': entry('Loaded voltage divider', 'Load is across the bottom resistor. Static ideal DC model, not a regulated supply or universal level shifter.',
                           ('Supply voltage','5 V'),('Top resistor','10 kohm'),('Bottom resistor','10 kohm'),('Load resistance','10 kohm')),
    'rcfilter': entry('RC time constant and cutoff', 'Ideal unloaded first-order filter. Loading, parasitics and ratings are not checked.',
                      ('Resistance','10 kohm'),('Capacitance','100 nF')),
    'rccharge': entry('RC charging from zero', 'Ideal source and capacitor initially at zero volts. No safe-discharge or component-rating verification.',
                      ('Resistance','10 kohm'),('Capacitance','100 uF'),('Supply voltage','5 V'),('Elapsed time','1 s')),
    'rcdischarge': entry('RC discharge', 'Ideal discharge from stated initial voltage. Stored energy can be hazardous; no actual discharge is measured.',
                         ('Resistance','10 kohm'),('Capacitance','100 uF'),('Initial capacitor voltage','5 V'),('Elapsed time','1 s')),
    'logic': entry('Static logic-level margins', 'Use worst-case datasheet limits. Absolute maximum is a damage limit, not a recommended operating target. Timing/load/backfeeding remain unchecked.',
                   ('Driver VOL maximum','0.4 V'),('Driver VOH minimum','2.9 V'),('Receiver VIL maximum','0.8 V'),
                   ('Receiver VIH minimum','2 V'),('Maximum actual driver output','3.3 V'),('Receiver absolute maximum input','3.6 V')),
    'linearreg': entry('Linear-regulator power estimate', 'Ignores quiescent current. Dropout, stability, thermal resistance and junction temperature require checking.',
                       ('Input voltage','12 V'),('Output voltage','5 V'),('Load current','200 mA')),
    'capacitive': entry('Capacitive reactance', 'Ideal sinusoidal steady state; frequency in Hz, not rad/s. ESR and self-resonance omitted.',
                        ('Frequency','1 kHz'),('Capacitance','100 nF')),
    'inductive': entry('Inductive reactance', 'Ideal sinusoidal steady state; frequency in Hz, not rad/s. Resistance, saturation and self-resonance omitted.',
                       ('Frequency','1 kHz'),('Inductance','10 mH')),
    'pullup': entry('Pull-up current and rise time', 'Lumped ideal RC. Rail-percentage rise times are not logic thresholds or a bus-compliance check.',
                    ('Pull-up rail voltage','3.3 V'),('Pull-up resistance','4.7 kohm'),('Total bus capacitance','100 pF')),
    'battery': entry('Energy-based runtime estimate', 'Use usable battery-side Wh, not mAh alone. Constant load/efficiency assumed; no charger or protection design.',
                     ('Usable battery-side energy','10 Wh'),('Constant load power','2 W'),('Conversion efficiency','85 %')),
}
