from pathlib import Path

from db.import_common import MATRIX_DIR, MODELS_DIR, PROCESSED_DIR, RAW_DIR, ROOT, parser, settings
from db.import_models import import_models
from db.import_raw import import_raw
from db.import_training import import_training


def main():
    args_parser = parser('Run raw, training, and model imports in dependency order.')
    args_parser.add_argument('--raw-dir', type=Path, default=RAW_DIR)
    args_parser.add_argument('--processed-dir', type=Path, default=PROCESSED_DIR)
    args_parser.add_argument('--matrix-dir', type=Path, default=MATRIX_DIR)
    args_parser.add_argument('--models-dir', type=Path, default=MODELS_DIR)
    args_parser.add_argument('--development-summary', type=Path, default=ROOT / 'stage3_agg_v2_summary.csv')
    args_parser.add_argument('--check-only', action='store_true', help='Verify all local assets without database writes')
    args = args_parser.parse_args()
    config = settings(args.env_file)
    import_raw(config, args.raw_dir, args.processed_dir, check_only=args.check_only)
    import_training(config, args.processed_dir, args.matrix_dir, check_only=args.check_only)
    import_models(config, args.models_dir, args.processed_dir, args.development_summary, check_only=args.check_only)


if __name__ == '__main__':
    main()
