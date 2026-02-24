# Graviton Mapper

A Python tool that maps x86-based EC2 and RDS instances to AWS Graviton-based instances using the AWS Pricing API and a rules-based engine.

## Features

- Maps x86 instance types to their Graviton equivalents (Graviton2, Graviton3, Graviton4)
- Supports both EC2 and RDS instance mapping
- Validates instance availability in specified AWS regions using Pricing API
- Enforces vCPU limits for different Graviton generations:
  - Graviton2: 64 vCPUs max
  - Graviton3: 64 vCPUs max
  - Graviton4: 192 vCPUs max
- Database engine validation for RDS (PostgreSQL, MySQL, MariaDB, Aurora)
- Externalized mapping rules in JSON for easy customization

## Prerequisites

- Python 3.6+
- boto3
- AWS credentials configured

## Installation

```bash
pip install boto3
aws configure
```

## Usage

### EC2 Instance Mapping

```python
from graviton_mapper import GravitonMapper

# Initialize mapper for EC2
mapper = GravitonMapper(region='us-east-1', service_type='ec2')

# Map a single instance
result = mapper.map_to_graviton('m5.large')

if result['available']:
    print(f"✓ {result['source']} → {result['target']}")
else:
    print(f"✗ Cannot map: {result['reason']}")
```

### RDS Instance Mapping

```python
from graviton_mapper import GravitonMapper

# Initialize mapper for RDS with database engine
mapper = GravitonMapper(region='us-east-1', service_type='rds', engine='postgres')

# Map RDS instance
result = mapper.map_to_graviton('db.m5.large')

if result['available']:
    print(f"✓ {result['source']} → {result['target']}")
else:
    print(f"✗ Cannot map: {result['reason']}")
```

**Supported RDS Engines:**
- `postgres` - PostgreSQL
- `mysql` - MySQL
- `mariadb` - MariaDB
- `aurora-mysql` - Aurora MySQL
- `aurora-postgresql` - Aurora PostgreSQL

### Map Multiple Instances

```python
# EC2 instances
ec2_mapper = GravitonMapper(region='us-east-1', service_type='ec2')
instances = ['m5.xlarge', 'c5.2xlarge', 't3.medium', 'r6i.large']

for instance in instances:
    result = ec2_mapper.map_to_graviton(instance)
    print(f"{instance} → {result.get('target', 'N/A')} (Available: {result['available']})")

# RDS instances
rds_mapper = GravitonMapper(region='us-east-1', service_type='rds', engine='mysql')
rds_instances = ['db.m5.large', 'db.r5.xlarge', 'db.t3.medium']

for instance in rds_instances:
    result = rds_mapper.map_to_graviton(instance)
    print(f"{instance} → {result.get('target', 'N/A')} (Available: {result['available']})")
```

### Custom Rules File

```python
mapper = GravitonMapper(region='us-west-2', rules_file='custom_rules.json')
```

## Response Format

```python
{
    'source': 'm5.large',
    'target': 'm6g.large',
    'available': True,
    'source_details': {...},  # Instance attributes from Pricing API
    'target_details': {...}   # Instance attributes from Pricing API
}
```

### Error Response

```python
{
    'source': 'm5.24xlarge',
    'target': 'm6g.24xlarge',
    'available': False,
    'reason': 'Exceeds graviton2 vCPU limit (96 > 64)',
    'vcpu': 96,
    'vcpu_limit': 64
}
```

## Supported Instance Mappings

### EC2 Instances

#### General Purpose
- m4, m5, m5a, m5d, m5dn → m6g/m6gd
- m6a, m6i, m6id → m7g/m7gd
- m7i, m7i-flex → m8g (Graviton4)

#### Compute Optimized
- c1, c4, c5, c5a, c5d, c5n → c6g/c6gd/c6gn
- c6a, c6i, c6id, c6in → c7g/c7gd/c7gn
- c7a, c7i, c7i-flex → c8g (Graviton4)

#### Memory Optimized
- r4, r5, r5a, r5b, r5d → r6g/r6gd
- r6a, r6i, r6id → r7g/r7gd
- r7i → r8g (Graviton4)

#### Burstable
- t2, t3, t3a → t4g

#### Storage Optimized
- i3 → i4g
- i3en → is4gen
- i4i → i4g

#### Accelerated Computing
- g4dn → g5g

#### High Performance Computing
- hpc6a → hpc7g

### RDS Instances

#### General Purpose
- m4, m5, m5d → m6g/m6gd
- m6i, m6id → m7g/m7gd
- m7i → m8g (Graviton4)

#### Memory Optimized
- r4, r5, r5b, r5d → r6g/r6gd
- r6i, r6id → r7g/r7gd
- r7i → r8g (Graviton4)

#### Burstable
- t2, t3 → t4g

**Note:** RDS does not support compute-optimized (C family) or storage-optimized instances for standard deployments.

## Customizing Mappings

Edit `mapping_rules.json` to add or modify mappings:

```json
{
  "graviton_vcpu_limits": {
    "graviton2": 64,
    "graviton3": 64,
    "graviton4": 192
  },
  "graviton_generations": {
    "m6g": "graviton2",
    "m7g": "graviton3",
    "m8g": "graviton4"
  },
  "ec2_instance_family_mappings": {
    "m5": "m6g",
    "your_family": "graviton_family"
  },
  "rds_instance_family_mappings": {
    "m5": "m6g",
    "your_family": "graviton_family"
  }
}
```

Leave mapping value as empty string `""` for instances with no Graviton equivalent.

## AWS Permissions Required

The tool requires AWS credentials with the following permission:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "pricing:GetProducts"
      ],
      "Resource": "*"
    }
  ]
}
```

## Example Output

```bash
$ python graviton_mapper.py
{
  "source": "m5.large",
  "target": "m6g.large",
  "available": true,
  "source_details": {
    "instanceType": "m5.large",
    "vcpu": "2",
    "memory": "8 GiB",
    "processorArchitecture": "64-bit"
  },
  "target_details": {
    "instanceType": "m6g.large",
    "vcpu": "2",
    "memory": "8 GiB",
    "processorArchitecture": "64-bit",
    "physicalProcessor": "AWS Graviton2 Processor"
  }
}
```

## Notes

- The Pricing API is only available in `us-east-1` region (automatically handled)
- Network-optimized variants (e.g., m5n, r5n) are not mapped as Graviton equivalents don't exist for all families
- High-memory X instances (x1, x1e, x2*) have no direct Graviton mapping
- Some accelerated computing instances have no Graviton equivalent
- **Performance improvements have not been factored into the mappings** - mappings are based on instance size equivalence only

## License

MIT
