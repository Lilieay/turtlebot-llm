"""Install the local YOLO ROS package and standalone runner."""

from setuptools import find_packages, setup


setup(
    name='yolo_pkg',
    version='0.1.0',
    packages=find_packages(exclude=['test']),
    data_files=[
        ('share/ament_index/resource_index/packages', ['resource/yolo_pkg']),
        ('share/yolo_pkg', ['package.xml']),
        ('share/yolo_pkg/config', ['config/labels.example.json']),
    ],
    install_requires=['setuptools'],
    zip_safe=False,
    maintainer='TurtleBot team',
    maintainer_email='maintainer@example.com',
    description='Local YOLOE object observations compatible with vlm_pkg',
    license='AGPL-3.0-or-later',
    entry_points={'console_scripts': [
        'yolo_node = yolo_pkg.node:main',
        'yolo_camera = yolo_pkg.cli:main',
    ]},
)
