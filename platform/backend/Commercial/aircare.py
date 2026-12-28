"""Aircare's enquiry classification vocabulary (independent of workflow status)."""
ENQUIRY_CHOICES = {
    'principal': ['Ecoair', 'ACSSIPL', 'Oxycom'],
    'product_group': ['Duct - regular', 'Special Project', 'DEC', 'IDEC', 'IEC', 'HVLS', 'Ecoair cooler', 'Exhaust fans', 'Trading', 'Air conditioning', 'Contracting', 'Turn key Project', 'Cooler Project'],
    'priority': ['High', 'Medium', 'Low'],
    'stages': ['Preliminary discussions', 'Technical discussion', 'Budgetary proposal', 'Detailed proposal', 'Negotiation', 'Finalization'],
    'probability': ['10', '20', '30', '50', '70', '80', '90', '100'],
    'region': ['North', 'East', 'West', 'South'],
    'opportunity_status': ['Active', 'Won', 'Lost', 'Dropped', 'In active', 'Hold', 'Regret'],
    'sales_channel_source': ['Direct', 'Consultant', 'Agent', 'Website', 'India Mart', 'Trade India', 'Contractor'],
    'segment': ['Agriculture', 'Automobile', 'Auto Ancillary', 'Chemical', 'Commercial', 'Engineering', 'FMCG', 'Food & Beverages', 'Pharma', 'Print & Packaging', 'Tyre', 'Textile', 'Hospitals', 'Hospitality', 'Solar', 'Aviation', 'Power plant', 'Railways', 'Aerospaces'],
    'application': ['Building cooling', 'Compressor inlet cooling', 'Dining area cooling', 'Factory shed cooling', 'Kitchen area cooling', 'Marriage hall cooling', 'Banquet hall cooling', 'Office cooling', 'Packaging area cooling', 'Panel room cooling', 'People assembly area cooling', 'Production area cooling', 'Spot cooling', 'Warehouse cooling', 'Laboratory cooling', 'Positive pressure system'],
}
