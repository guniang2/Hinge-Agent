from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """沙箱API服务基础配置信息"""
    log_level: str = "INFO"  # 日志等级
    server_timeout_minutes: int = 60  # 服务超时时间单位为分钟
    allowed_file_roots: str = "/home/ubuntu,/tmp,/sandbox"  # 允许文件工具访问的目录列表，逗号分隔
    max_file_read_length: int = 200000  # 单次文件读取最大返回字符数
    max_shell_output_length: int = 200000  # 单次Shell输出最大返回字符数
    max_console_record_output_length: int = 50000  # 单条控制台记录最大返回字符数
    sandbox_egress_allowlist: str = ""  # 常见Shell网络命令允许访问的主机列表，逗号分隔

    # 使用pydantic v2提供的写法完成环境变量信息的声明
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache()
def get_settings() -> Settings:
    return Settings()
